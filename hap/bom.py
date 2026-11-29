"""
BOM (Byte Order Mark) handling for MCP stdio protocol.

Windows PowerShell 5.1 compatibility (§4.1, C-18).
"""

from typing import Any

UTF8_BOM = b"\xef\xbb\xbf"


def strip_bom(data: bytes) -> bytes:
    """
    Strip single leading UTF-8 BOM from bytes.

    Accepts:
    - Single UTF-8 BOM at start (strips it)
    - No BOM (passes through)

    Rejects:
    - Multiple BOMs
    - Other leading junk before JSON-RPC messages

    Args:
        data: Input bytes

    Returns:
        Bytes with BOM removed if present

    Raises:
        ValueError: If input has invalid leading junk (not BOM, not clean)
    """
    if data.startswith(UTF8_BOM):
        # Check for double BOM
        if data[3:].startswith(UTF8_BOM):
            raise ValueError("Multiple BOMs detected")
        return data[3:]

    # No BOM - check for other leading junk
    # Valid JSON-RPC should start with '{' or whitespace
    if data and data[0:1] not in (b"{", b" ", b"\t", b"\n", b"\r", b""):
        raise ValueError("Invalid leading bytes")

    return data


def checked_text_stream(binary: Any) -> Any:
    """Return a UTF-8 text stream over ``binary`` after checking its leading bytes."""
    raise NotImplementedError("checked_text_stream")
