"""Unit tests for connection parameters and secret hygiene (H01, H02)."""

import logging
from pathlib import Path
from typing import Any
from unittest.mock import patch

import psycopg
import pytest

from hap.config import Config, DatabaseConfig
from hap.db import connection_params, get_connection
from hap.errors import DatabaseError
from tests.unit.helpers import NASTY, write_secrets


def make_config(secret_dir: Path) -> Config:
    return Config(
        database=DatabaseConfig(host="dbhost", port=5433, name="hapdb", secret_dir=secret_dir),
        request_ttl_seconds=90,
    )


def test_reserved_characters_reach_parameters_unchanged(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"hap_executor": NASTY + "\n"})
    params = connection_params(make_config(tmp_path), "hap_executor")
    assert params["password"] == NASTY
    assert params["user"] == "hap_executor"
    assert params["host"] == "dbhost"
    assert params["port"] == 5433
    assert params["dbname"] == "hapdb"


def test_get_connection_passes_keywords_and_builds_no_uri(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"hap_observer": NASTY})
    with patch("psycopg.connect") as connect:
        with get_connection(make_config(tmp_path), "hap_observer"):
            pass
    assert connect.call_args.args == ()
    assert connect.call_args.kwargs["password"] == NASTY
    for key, value in connect.call_args.kwargs.items():
        if key != "password":
            assert NASTY not in str(value)
        assert "postgresql://" not in str(value)


def test_driver_error_text_is_not_logged_or_raised(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_secrets(tmp_path, {"hap_executor": NASTY})
    leaking: Any = psycopg.OperationalError(f"connection failed, password {NASTY}")
    caplog.set_level(logging.DEBUG)
    with patch("psycopg.connect", side_effect=leaking):
        with pytest.raises(DatabaseError) as info:
            with get_connection(make_config(tmp_path), "hap_executor"):
                pass
    assert NASTY not in str(info.value)
    assert NASTY not in repr(info.value)
    assert NASTY not in caplog.text
    assert info.value.__cause__ is None or NASTY not in str(info.value.__cause__)


def test_missing_file_error_does_not_show_other_secrets(tmp_path: Path) -> None:
    write_secrets(tmp_path, {"hap_observer": NASTY})
    with pytest.raises(ValueError) as info:
        connection_params(make_config(tmp_path), "hap_executor")
    assert NASTY not in str(info.value)
