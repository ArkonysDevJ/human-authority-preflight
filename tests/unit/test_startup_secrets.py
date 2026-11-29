"""Unit tests for secret files and per-process role selection (H01)."""

import asyncio
import io
import json
import os
import sys
from collections.abc import Coroutine
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import psycopg
import pytest

from hap.config import load_config, load_password, load_startup_config
from tests.unit.helpers import NASTY, base_env, write_secrets

UUID = "11111111-1111-1111-1111-111111111111"


def test_password_file_has_no_extension(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"hap_executor": "abc"})
    assert load_password(tmp_path, "hap_executor") == "abc"


def test_txt_file_is_not_read(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"hap_executor.txt": "abc"})
    with pytest.raises(ValueError, match="hap_executor"):
        load_password(tmp_path, "hap_executor")


def test_one_trailing_newline_removed(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"a": "pw\n", "b": "pw\r\n", "c": "pw\n\n"})
    assert load_password(tmp_path, "a") == "pw"
    assert load_password(tmp_path, "b") == "pw"
    assert load_password(tmp_path, "c") == "pw\n"


def test_nothing_else_is_altered(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"r": f"  {NASTY}\t \n"})
    assert load_password(tmp_path, "r") == f"  {NASTY}\t "


def test_empty_file_is_rejected(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"r": "\n"})
    with pytest.raises(ValueError, match="r"):
        load_password(tmp_path, "r")


@pytest.mark.parametrize("role", ["../x", "a/b", "..", "", "a\\b"])
def test_role_must_be_a_plain_file_name(tmp_path: Path, role: str) -> None:
    write_secrets(tmp_path, {"x": "pw"})
    with pytest.raises(ValueError):
        load_password(tmp_path / "sub", role)


@pytest.mark.parametrize("role", ["hap_executor", "hap_observer"])
def test_startup_config_reads_only_own_file(tmp_path: Path, role: str) -> None:
    write_secrets(tmp_path, {role: "pw"})
    with patch.dict(os.environ, base_env(tmp_path), clear=True):
        config = load_startup_config(role)
    assert config.database.host == "dbhost"
    assert config.database.port == 5433
    assert config.database.name == "hapdb"


def test_startup_config_missing_file_names_the_file(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"hap_observer": NASTY})
    with patch.dict(os.environ, base_env(tmp_path), clear=True):
        with pytest.raises(ValueError, match="hap_executor") as info:
            load_startup_config("hap_executor")
    assert NASTY not in str(info.value)


@pytest.mark.parametrize("missing", ["HAP_DB_HOST", "HAP_DB_PORT", "HAP_DB_NAME"])
def test_missing_db_variable_is_named(tmp_path: Path, missing: str) -> None:
    write_secrets(tmp_path, {"hap_executor": "pw"})
    env = base_env(tmp_path)
    del env[missing]
    with patch.dict(os.environ, env, clear=True):
        with pytest.raises(ValueError, match=missing):
            load_config()


# ---- processes ----------------------------------------------------------------------------


def _run_observe() -> int:
    from hap.observe.main import observe

    with patch.object(sys, "argv", ["hap.observe"]):
        return observe()


def _run_decide() -> int:
    from hap.decide.main import decide

    with patch.object(sys, "argv", ["hap.decide", "approve", UUID]):
        return decide()


def _run_mcp() -> int:
    from hap.mcp_server.main import main

    def fake_run(coro: Coroutine[Any, Any, None]) -> None:
        coro.close()

    with patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b""))):
        with patch.object(asyncio, "run", fake_run):
            return main()


PROCESSES = [
    ("observe", _run_observe, "hap_observer", "hap_executor"),
    ("decide", _run_decide, "hap_decider", "hap_observer"),
    ("mcp_server", _run_mcp, "hap_executor", "hap_observer"),
]


@pytest.mark.parametrize(("name", "runner", "own", "other"), PROCESSES)
def test_process_without_own_file_exits_nonzero(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    runner: Any,
    own: str,
    other: str,
) -> None:
    write_secrets(tmp_path, {other: NASTY})
    with patch.dict(os.environ, base_env(tmp_path), clear=True):
        with patch("psycopg.connect", side_effect=AssertionError("must not connect")):
            code = runner()
    captured = capsys.readouterr()
    assert code != 0
    if name == "decide":
        # E1-P6 (DN-38): hap.decide prints the closed public shape, not the diagnostic.
        assert json.loads(captured.err)["reason"] == "unavailable"
    else:
        assert own in captured.err
    assert NASTY not in captured.out + captured.err


@pytest.mark.parametrize(("name", "runner", "own", "other"), PROCESSES)
@pytest.mark.parametrize("missing", ["HAP_DB_HOST", "HAP_DB_PORT", "HAP_DB_NAME"])
def test_process_missing_db_variable_names_it(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    runner: Any,
    own: str,
    other: str,
    missing: str,
) -> None:
    write_secrets(tmp_path, {own: NASTY})
    env = base_env(tmp_path)
    del env[missing]
    with patch.dict(os.environ, env, clear=True):
        code = runner()
    captured = capsys.readouterr()
    assert code != 0
    if name == "decide":
        assert json.loads(captured.err)["reason"] == "unavailable"
    else:
        assert missing in captured.err
    assert NASTY not in captured.out + captured.err


@pytest.mark.parametrize(
    ("name", "runner", "own"),
    [(n, r, o) for n, r, o, _ in PROCESSES if n != "mcp_server"],
)
def test_process_connects_as_its_role_with_only_its_file(
    tmp_path: Path, name: str, runner: Any, own: str
) -> None:
    write_secrets(tmp_path, {own: NASTY + "\n"})
    with patch.dict(os.environ, base_env(tmp_path), clear=True):
        with patch("psycopg.connect", side_effect=psycopg.OperationalError("down")) as connect:
            runner()
    assert connect.call_count == 1
    assert connect.call_args.kwargs["user"] == own
    assert connect.call_args.kwargs["password"] == NASTY
    assert connect.call_args.kwargs["host"] == "dbhost"
    assert connect.call_args.kwargs["port"] == 5433
    assert connect.call_args.kwargs["dbname"] == "hapdb"


def test_mcp_server_starts_with_only_executor_file(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"hap_executor": "pw"})
    with patch.dict(os.environ, base_env(tmp_path), clear=True):
        assert _run_mcp() == 0
