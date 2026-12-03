"""
MCP server implementation for HAP.

Exposes exactly three tools over stdio: request_operation, get_request, execute_request.
"""

import json
import logging
import sys
from typing import Any

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from hap.bom import checked_text_stream
from hap.catalog import CATALOG
from hap.config import load_config, load_startup_config
from hap.mcp_server.tools import TOOL_SCHEMAS, handle_tool_call
from hap.models import build_rejection

logger = logging.getLogger(__name__)

# Create MCP server
app = Server("hap")


def _describe_parameter(name: str, spec: dict[str, Any], required: bool) -> str:
    """One catalog parameter as text, e.g. ``counter: A | B`` or ``note?: string``."""
    values = spec.get("enum")
    shown = " | ".join(str(v) for v in values) if values else str(spec.get("type", "any"))
    return f"{name}{'' if required else '?'}: {shown}"


def request_operation_description() -> str:
    """The ``request_operation`` tool description, with the catalog read from ``CATALOG``."""
    entries = []
    for operation in sorted(CATALOG):
        schema = CATALOG[operation]["params_schema"]
        required = set(schema.get("required", []))
        parameters = ", ".join(
            _describe_parameter(name, spec, name in required)
            for name, spec in schema.get("properties", {}).items()
        )
        entries.append(f"{operation}({parameters})")
    return (
        "Create a pending operation request. A human approves or denies it in the console. "
        f"Catalog: {', '.join(entries)}."
    )


@app.list_tools()
async def list_tools() -> list[types.Tool]:
    """
    List available tools.

    Returns exactly three tools per §4.2.
    """
    return [
        types.Tool(
            name="request_operation",
            description=request_operation_description(),
            inputSchema=TOOL_SCHEMAS["request_operation"],
        ),
        types.Tool(
            name="get_request",
            description="Get current state of a request",
            inputSchema=TOOL_SCHEMAS["get_request"],
        ),
        types.Tool(
            name="execute_request",
            description="Execute an approved request",
            inputSchema=TOOL_SCHEMAS["execute_request"],
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[types.TextContent]:
    """
    Handle tool calls.

    Every reply has the nine public fields. A configuration or other failure inside the
    call replies ``rejected`` / ``unavailable``; the diagnostic goes to the log by
    exception type only (never the message, a path or an environment value).

    Args:
        name: Tool name
        arguments: Tool arguments

    Returns:
        Tool result as text content
    """
    try:
        config = load_config()
        result = handle_tool_call(config, name, arguments)
    except Exception as e:
        logger.error("Tool %s unavailable (%s)", name, type(e).__name__)
        result = build_rejection("unavailable")

    return [types.TextContent(type="text", text=json.dumps(result))]


def main() -> int:
    """
    Run MCP server over stdio.

    The stream is checked by ``hap.bom`` before the SDK reads it: one leading UTF-8 BOM
    is removed, any other leading bytes end the session before any request is processed.

    Returns:
        Exit code (0 for success)
    """
    # Set up logging to stderr (stdout reserved for protocol)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        stream=sys.stderr,
    )

    try:
        load_startup_config("hap_executor")
    except ValueError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 1

    try:
        stdin = checked_text_stream(sys.stdin.buffer)
    except ValueError as e:
        print(f"Transport error: {e}; session ended", file=sys.stderr)
        return 1

    import asyncio

    import anyio

    async def run_server() -> None:
        async with stdio_server(stdin=anyio.wrap_file(stdin)) as (read_stream, write_stream):
            await app.run(read_stream, write_stream, app.create_initialization_options())

    asyncio.run(run_server())

    return 0
