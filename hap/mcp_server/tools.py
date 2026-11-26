"""
MCP tool implementations for HAP.
"""

import logging
from typing import Any
from uuid import UUID

from hap.config import Config
from hap.db import get_connection, transaction
from hap.errors import NotFoundError, RejectedError, sanitize_error
from hap.executor import create_request, execute_request, get_request
from hap.models import build_rejection

logger = logging.getLogger(__name__)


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
                return create_request(conn, config, operation, params)

    except RejectedError as e:
        reason = sanitize_error(e, "request_operation")
        return build_rejection(reason, operation=operation, params=params)
    except Exception as e:
        reason = sanitize_error(e, "request_operation")
        return build_rejection(reason, operation=operation, params=params)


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
                return get_request(conn, request_uuid, check_expiry=True)

    except NotFoundError as e:
        reason = sanitize_error(e, "get_request")
        return build_rejection(reason, request_id=request_id)
    except Exception as e:
        reason = sanitize_error(e, "get_request")
        return build_rejection(reason, request_id=request_id)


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
                return execute_request(conn, request_uuid)

    except NotFoundError as e:
        reason = sanitize_error(e, "execute_request")
        return build_rejection(reason, request_id=request_id)
    except RejectedError as e:
        reason = sanitize_error(e, "execute_request")
        return build_rejection(reason, request_id=request_id)
    except Exception as e:
        reason = sanitize_error(e, "execute_request")
        return build_rejection(reason, request_id=request_id)
