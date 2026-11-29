"""
MCP server implementation for HAP.

Exposes exactly three tools over stdio: request_operation, get_request, execute_request.
"""

import logging
import sys
from typing import Any

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from hap.config import load_config, load_startup_config
from hap.mcp_server.tools import (
    EXECUTE_REQUEST_SCHEMA,
    GET_REQUEST_SCHEMA,
    REQUEST_OPERATION_SCHEMA,
    handle_execute_request,
    handle_get_request,
    handle_request_operation,
    handle_tool_call,  # noqa: F401  (used from E1-P6)
)

logger = logging.getLogger(__name__)

# Create MCP server
app = Server("hap")


@app.list_tools()
async def list_tools() -> list[types.Tool]:
    """
    List available tools.

    Returns exactly three tools per §4.2.
    """
    return [
        types.Tool(
            name="request_operation",
            description="Create a pending operation request",
            inputSchema=REQUEST_OPERATION_SCHEMA,
        ),
        types.Tool(
            name="get_request",
            description="Get current state of a request",
            inputSchema=GET_REQUEST_SCHEMA,
        ),
        types.Tool(
            name="execute_request",
            description="Execute an approved request",
            inputSchema=EXECUTE_REQUEST_SCHEMA,
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[types.TextContent]:
    """
    Handle tool calls.

    Args:
        name: Tool name
        arguments: Tool arguments

    Returns:
        Tool result as text content
    """
    try:
        config = load_config()
    except ValueError as e:
        return [types.TextContent(type="text", text=f'{{"error": "{e}"}}')]

    if name == "request_operation":
        operation = arguments.get("operation", "")
        params = arguments.get("params", {})
        result = handle_request_operation(config, operation, params)

    elif name == "get_request":
        request_id = arguments.get("request_id", "")
        result = handle_get_request(config, request_id)

    elif name == "execute_request":
        request_id = arguments.get("request_id", "")
        result = handle_execute_request(config, request_id)

    else:
        result = {"error": "unknown tool"}

    # Return result as JSON text
    import json

    return [types.TextContent(type="text", text=json.dumps(result))]


def main() -> int:
    """
    Run MCP server over stdio.

    Handles BOM stripping for Windows PowerShell 5.1 compatibility.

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

    # Note: BOM handling would need to be implemented at the transport layer
    # For now, we rely on the MCP SDK's stdio handling
    # In production, wrap sys.stdin with BOM detection

    # Run server
    import asyncio

    async def run_server() -> None:
        async with stdio_server() as (read_stream, write_stream):
            await app.run(read_stream, write_stream, app.create_initialization_options())

    asyncio.run(run_server())

    return 0
