"""
BOM (Byte Order Mark) handling for the MCP stdio transport.

Windows PowerShell 5.1 compatibility (section 4.1, C-18): one leading UTF-8 BOM is
accepted and removed; any other bytes before the first JSON-RPC message are rejected.
"""

import io
from typing import Any

UTF8_BOM = b"\xef\xbb\xbf"
_ALLOWED_FIRST = (b"{", b" ", b"\t", b"\n", b"\r")
# A BOM plus one more byte is enough to tell a second BOM or junk from a message.
_HEAD_SIZE = len(UTF8_BOM) + 1


def strip_bom(data: bytes) -> bytes:
    """
    Strip a single leading UTF-8 BOM from bytes.

    Accepts a single BOM at the start, or no BOM, followed by whitespace or ``{``.

    Rejects multiple BOMs and any other leading bytes, with or without a BOM.

    Args:
        data: Input bytes

    Returns:
        Bytes with the BOM removed if present

    Raises:
        ValueError: If the input has invalid leading bytes
    """
    if data.startswith(UTF8_BOM):
        if data[3:].startswith(UTF8_BOM):
            raise ValueError("Multiple BOMs detected")
        data = data[3:]

    if data and data[0:1] not in _ALLOWED_FIRST:
        raise ValueError("Invalid leading bytes")

    return data


class _ReplayRaw(io.RawIOBase):
    """Raw reader: the checked head first, then the rest of the source, unchanged."""

    def __init__(self, head: bytes, source: Any) -> None:
        self._head = head
        self._source = source

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        if self._head:
            n = min(len(buffer), len(self._head))
            buffer[:n] = self._head[:n]
            self._head = self._head[n:]
            return n
        data = self._source.read1(len(buffer))
        n = len(data)
        buffer[:n] = data
        return n


def checked_text_stream(binary: Any) -> Any:
    """
    Check the leading bytes of ``binary`` and return a UTF-8 text stream over it.

    ``binary`` must offer ``read1``. At most four head bytes are read before the check;
    the stream is otherwise passed through unchanged, minus one leading BOM.

    Raises:
        ValueError: If the stream starts with a second BOM or with other bytes
    """
    head = b""
    while len(head) < _HEAD_SIZE:
        chunk = binary.read1(_HEAD_SIZE - len(head))
        if not chunk:
            break
        head += chunk
        # Without a BOM prefix one byte decides; do not wait for more.
        if not UTF8_BOM.startswith(head[:1]):
            break
    checked = strip_bom(head)
    return io.TextIOWrapper(io.BufferedReader(_ReplayRaw(checked, binary)), encoding="utf-8")
