"""
Unit tests for BOM (Byte Order Mark) handling.

Tests Windows PowerShell 5.1 compatibility requirement (§4.1, C-18).
"""

import io
import sys
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from hap.bom import checked_text_stream, strip_bom
from hap.mcp_server import main as server


def test_single_bom_accepted() -> None:
    """Test single UTF-8 BOM is accepted and stripped."""
    data = b"\xef\xbb\xbf" + b'{"jsonrpc": "2.0"}'
    result = strip_bom(data)
    assert result == b'{"jsonrpc": "2.0"}'


def test_no_bom_accepted() -> None:
    """Test data without BOM is accepted unchanged."""
    data = b'{"jsonrpc": "2.0"}'
    result = strip_bom(data)
    assert result == data


def test_double_bom_rejected() -> None:
    """Test double BOM is rejected."""
    data = b"\xef\xbb\xbf" + b"\xef\xbb\xbf" + b'{"jsonrpc": "2.0"}'
    with pytest.raises(ValueError, match="Multiple BOMs"):
        strip_bom(data)


def test_other_leading_junk_rejected() -> None:
    """Test other leading junk (not BOM, not JSON) is rejected."""
    data = b"\xff\xfe" + b'{"jsonrpc": "2.0"}'  # UTF-16 LE BOM
    with pytest.raises(ValueError, match="Invalid leading bytes"):
        strip_bom(data)


def test_bom_stripping_preserves_rest() -> None:
    """Test BOM stripping preserves rest of stream."""
    data = b"\xef\xbb\xbf" + b'{"key": "value", "other": 123}'
    result = strip_bom(data)
    assert result == b'{"key": "value", "other": 123}'
    assert len(result) == len(data) - 3


def test_whitespace_before_json() -> None:
    """Test leading whitespace is accepted (no BOM)."""
    data = b'  \n{"jsonrpc": "2.0"}'
    result = strip_bom(data)
    assert result == data


def test_empty_input() -> None:
    """Test empty input is handled."""
    data = b""
    result = strip_bom(data)
    assert result == b""


BOM = b"\xef\xbb\xbf"
MESSAGE = b'{"jsonrpc": "2.0", "id": 1, "method": "initialize"}\n'


def test_bom_followed_by_junk_is_rejected() -> None:
    with pytest.raises(ValueError, match="Invalid leading bytes"):
        strip_bom(BOM + b"xyz")


def test_the_unit_tests_use_the_real_module() -> None:
    assert strip_bom.__module__ == "hap.bom"


@pytest.mark.parametrize("prefix", [b"", BOM, b"  "])
def test_checked_stream_passes_the_rest_through_unchanged(prefix: bytes) -> None:
    stream = checked_text_stream(io.BytesIO(prefix + MESSAGE + MESSAGE))
    assert (
        stream.read().encode("utf-8")
        == (prefix[3:] if prefix == BOM else prefix) + MESSAGE + MESSAGE
    )


@pytest.mark.parametrize(
    "stream",
    [BOM + BOM + MESSAGE, b"junk" + MESSAGE, BOM + b"junk" + MESSAGE, b"\xff\xfe" + MESSAGE],
)
def test_checked_stream_rejects_bad_starts(stream: bytes) -> None:
    with pytest.raises(ValueError):
        checked_text_stream(io.BytesIO(stream))


def test_checked_stream_accepts_an_empty_stream() -> None:
    assert checked_text_stream(io.BytesIO(b"")).read() == ""


def run_server(raw: bytes) -> tuple[int, list[str]]:
    """Run the real ``main()``; return its exit code and what the SDK's reader would see."""
    seen: list[str] = []

    @asynccontextmanager
    async def fake_stdio(stdin: Any = None, stdout: Any = None) -> Any:
        seen.append(await stdin.read())
        yield (object(), object())

    async def fake_run(*args: Any, **kwargs: Any) -> None:
        return None

    fake_stdin = SimpleNamespace(buffer=io.BytesIO(raw))
    with (
        patch.object(sys, "stdin", fake_stdin),
        patch.object(server, "stdio_server", fake_stdio),
        patch.object(server.app, "run", fake_run),
        patch.object(server, "load_startup_config"),
    ):
        return server.main(), seen


@pytest.mark.parametrize("prefix", [b"", BOM])
def test_server_transport_removes_one_bom_and_nothing_else(prefix: bytes) -> None:
    code, seen = run_server(prefix + MESSAGE)
    assert code == 0
    assert seen == [MESSAGE.decode("utf-8")]


@pytest.mark.parametrize("raw", [BOM + BOM + MESSAGE, b"junk" + MESSAGE, BOM + b"x" + MESSAGE])
def test_server_transport_ends_the_session_on_a_bad_start(
    raw: bytes, capsys: pytest.CaptureFixture[str]
) -> None:
    code, seen = run_server(raw)
    assert code != 0
    assert seen == [], "no request may be processed"
    assert capsys.readouterr().err.strip()
