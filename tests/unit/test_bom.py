"""
Unit tests for BOM (Byte Order Mark) handling.

Tests Windows PowerShell 5.1 compatibility requirement (§4.1, C-18).
"""

import pytest


def strip_bom(data: bytes) -> bytes:
    """
    Strip single leading UTF-8 BOM from bytes.

    Args:
        data: Input bytes

    Returns:
        Bytes with BOM removed if present

    Raises:
        ValueError: If input has invalid leading junk (not BOM, not clean)
    """
    UTF8_BOM = b"\xef\xbb\xbf"

    if data.startswith(UTF8_BOM):
        # Check for double BOM
        if data[3:].startswith(UTF8_BOM):
            raise ValueError("Multiple BOMs detected")
        return data[3:]

    # No BOM - check for other leading junk
    # Valid JSON-RPC should start with '{' or whitespace
    if data and data[0:1] not in (b"{", b" ", b"\t", b"\n", b"\r"):
        raise ValueError("Invalid leading bytes")

    return data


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
