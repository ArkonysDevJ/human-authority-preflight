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
    attempted: dict[str, Any] | None = None,
    prior_status: str | None = None,
) -> dict[str, Any]:
    """
    Build the reply for a failed operation.

    Args:
        attempted: Response computed inside the transaction before a failed commit, if any
        prior_status: Status the request had before the operation, for a confirmed rollback
    """
    reason = sanitize_error(exc, tool)
    if isinstance(exc, IndeterminateError):
        # No claim about the status. For creation, the id generated before the insert is
        # returned so the caller can reconcile with get_request.
        if attempted is not None and request_id is None:
            request_id = attempted.get("request_id")
        return build_rejection(
            INDETERMINATE_REASON,
            request_id,
            operation,
            params,
            outcome="indeterminate",
            status=None,
        )
    if isinstance(exc, RolledBackError):
        if prior_status is None:
            # Creation (no request exists) or a read: report a plain rejection, no status.
            if tool == "request_operation":
                return build_rejection(
                    "operation rolled back", None, operation, params, status=None
                )
            return build_rejection(
                reason, request_id, operation, params, outcome="rolled_back", status=None
            )
        return build_rejection(
            reason, request_id, operation, params, outcome="rolled_back", status=prior_status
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
    attempted: dict[str, Any] | None = None
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn):
                attempted = create_request(conn, config, operation, params)
        # The transaction has committed: only now is the reply produced.
        return attempted

    except Exception as e:
        return _failure(
            e, "request_operation", operation=operation, params=params, attempted=attempted
        )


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

    Executes approved, unexpired request once or returns stored result. The reply is
    produced only after the transaction has committed.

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

    attempted: dict[str, Any] | None = None
    try:
        with get_connection(config, "hap_executor") as conn:
            # Use SERIALIZABLE isolation for execution
            with transaction(conn, isolation_level="SERIALIZABLE"):
                attempted = execute_request(conn, request_uuid)
        return attempted

    except Exception as e:
        # A replay changes nothing but history: the prior status was "executed".
        prior = None
        if attempted is not None:
            prior = "executed" if attempted.get("outcome") == "replayed" else "approved"
        return _failure(e, "execute_request", request_id=request_id, prior_status=prior)
