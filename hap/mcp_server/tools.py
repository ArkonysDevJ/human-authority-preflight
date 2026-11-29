"""
MCP tool implementations for HAP.
"""

import logging
from typing import Any
from uuid import UUID

from hap.config import Config
from hap.db import get_connection, transaction
from hap.errors import (
    INDETERMINATE_REASON,
    IndeterminateError,
    RolledBackError,
    sanitize_error,
)
from hap.executor import create_request, execute_request, get_request
from hap.models import build_rejection

logger = logging.getLogger(__name__)


def _failure(
    exc: Exception,
    tool: str,
    request_id: str | None = None,
    operation: str = "",
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the reply for a failed operation without claiming a status when unsure."""
    reason = sanitize_error(exc, tool)
    if isinstance(exc, IndeterminateError):
        return build_rejection(
            INDETERMINATE_REASON,
            request_id,
            operation,
            params,
            outcome="indeterminate",
            status="unknown",
        )
    if isinstance(exc, RolledBackError):
        return build_rejection(
            reason, request_id, operation, params, outcome="rolled_back", status="unknown"
        )
    return build_rejection(reason, request_id, operation, params)


# Tool input schemas (all declare additionalProperties: false per §4.2)
REQUEST_OPERATION_SCHEMA = {
    "type": "object",
    "properties": {
        "operation": {"type": "string"},
        "params": {"type": "object"},
    },
    "required": ["operation", "params"],
    "additionalProperties": False,
}

GET_REQUEST_SCHEMA = {
    "type": "object",
    "properties": {
        "request_id": {"type": "string", "format": "uuid"},
    },
    "required": ["request_id"],
    "additionalProperties": False,
}

EXECUTE_REQUEST_SCHEMA = {
    "type": "object",
    "properties": {
        "request_id": {"type": "string", "format": "uuid"},
    },
    "required": ["request_id"],
    "additionalProperties": False,
}


def handle_request_operation(
    config: Config, operation: str, params: dict[str, Any]
) -> dict[str, Any]:
    """
    Handle request_operation tool call.

    Creates a pending request with no effect.

    Args:
        config: HAP configuration
        operation: Operation name
        params: Operation parameters

    Returns:
        Response dictionary
    """
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn):
                response = create_request(conn, config, operation, params)
        # The transaction has committed: only now is the reply produced.
        return response

    except Exception as e:
        return _failure(e, "request_operation", operation=operation, params=params)


def handle_get_request(config: Config, request_id: str) -> dict[str, Any]:
    """
    Handle get_request tool call.

    Returns request's current state, checking expiry.

    Args:
        config: HAP configuration
        request_id: Request UUID as string

    Returns:
        Response dictionary
    """
    try:
        request_uuid = UUID(request_id)
    except ValueError:
        return build_rejection("request not found", request_id=request_id)

    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn):
                response = get_request(conn, request_uuid, check_expiry=True)
        return response

    except Exception as e:
        return _failure(e, "get_request", request_id=request_id)


def handle_execute_request(config: Config, request_id: str) -> dict[str, Any]:
    """
    Handle execute_request tool call.

    Executes approved, unexpired request once or returns stored result.

    Args:
        config: HAP configuration
        request_id: Request UUID as string

    Returns:
        Response dictionary
    """
    try:
        request_uuid = UUID(request_id)
    except ValueError:
        return build_rejection("request not found", request_id=request_id)

    try:
        with get_connection(config, "hap_executor") as conn:
            # Use SERIALIZABLE isolation for execution
            with transaction(conn, isolation_level="SERIALIZABLE"):
                response = execute_request(conn, request_uuid)
        return response

    except Exception as e:
        return _failure(e, "execute_request", request_id=request_id)
