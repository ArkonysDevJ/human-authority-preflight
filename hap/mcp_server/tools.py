"""
MCP tool implementations for HAP.

Each handler runs its operation in one transaction and builds the reply only after the
commit. Domain outcomes (rejections) are normal results that the transaction commits.
Database failures are classified by phase: ``rolled_back`` when the rollback is
confirmed, ``indeterminate`` when the result cannot be known.
"""

import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection

from hap.config import Config
from hap.db import get_connection, transaction
from hap.errors import (
    INDETERMINATE_REASON,
    IndeterminateError,
    RolledBackError,
    sanitize_error,
)
from hap.executor import (
    create_request,
    execute_request,
    get_request,
    record_orphan,
    record_rollback,
)
from hap.models import build_rejection

logger = logging.getLogger(__name__)

NIL_UUID = "00000000-0000-0000-0000-000000000000"
NOT_RECORDED = "rolled back; invocation not recorded"


def _follow_up(config: Config, request_id: str | None) -> tuple[bool, str | None]:
    """
    Record a rolled-back invocation in a new transaction and read the current status.

    Returns ``(recorded, status)``. A failure here is visible in the reply, never silent.
    """
    if request_id is None:
        return False, None
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn):
                status = record_rollback(conn, request_id)
        return True, status
    except Exception as e:
        logger.error("Follow-up record failed (%s)", type(e).__name__)
        return False, None


def _failure(
    exc: Exception,
    tool: str,
    config: Config,
    request_id: str | None = None,
    operation: str = "",
    params: dict[str, Any] | None = None,
    attempted: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build the reply for a failed operation.

    Args:
        attempted: Response computed inside the transaction before a failed commit, if any
    """
    reason = sanitize_error(exc, tool)
    if isinstance(exc, IndeterminateError):
        # No claim about the status. The id lets the caller reconcile with get_request.
        return build_rejection(
            INDETERMINATE_REASON,
            request_id,
            operation,
            params,
            outcome="indeterminate",
            status=None,
        )
    if isinstance(exc, RolledBackError):
        if tool == "request_operation":
            # DN-32: no request exists after a confirmed rollback of creation, so there is
            # no request_id and no status; the outcome is rolled_back, not rejected.
            return build_rejection(
                "operation rolled back",
                None,
                operation,
                params,
                outcome="rolled_back",
                status=None,
            )
        recorded, current = _follow_up(config, request_id)
        status: str | None = None
        if tool == "execute_request":
            if attempted is not None:
                # The status before the call; a replay changed nothing but history.
                status = "executed" if attempted.get("outcome") == "replayed" else "approved"
            else:
                status = current
        return build_rejection(
            reason if recorded else NOT_RECORDED,
            request_id,
            operation,
            params,
            outcome="rolled_back",
            status=status,
        )
    return build_rejection(reason, request_id, operation, params)


def _run(
    config: Config,
    tool: str,
    work: Callable[[Connection[dict[str, Any]]], dict[str, Any]],
    *,
    isolation_level: str = "READ COMMITTED",
    request_id: str | None = None,
    operation: str = "",
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run ``work`` in one transaction and return its reply only after the commit."""
    attempted: dict[str, Any] | None = None
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn, isolation_level=isolation_level):
                attempted = work(conn)
        return attempted
    except Exception as e:
        return _failure(
            e,
            tool,
            config,
            request_id=request_id,
            operation=operation,
            params=params,
            attempted=attempted,
        )


def _malformed_id(config: Config, tool: str, request_id: str) -> dict[str, Any]:
    """Record an invocation whose request id is not a UUID, then reject it."""

    def work(conn: Connection[dict[str, Any]]) -> dict[str, Any]:
        record_orphan(conn, NIL_UUID, tool)
        return build_rejection("request not found", request_id=request_id)

    return _run(config, tool, work, request_id=request_id)


# Tool input schemas (all declare additionalProperties: false per section 4.2)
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

    Creates a pending request with no effect. The request id is generated here so that an
    indeterminate reply can name the request.
    """
    new_id = uuid4()
    return _run(
        config,
        "request_operation",
        lambda conn: create_request(conn, config, operation, params, new_id),
        request_id=str(new_id),
        operation=operation,
        params=params,
    )


def handle_get_request(config: Config, request_id: str) -> dict[str, Any]:
    """Handle get_request tool call: current state, lazily recording expiry."""
    try:
        request_uuid = UUID(request_id)
    except ValueError:
        return _malformed_id(config, "get_request", request_id)

    return _run(
        config,
        "get_request",
        lambda conn: get_request(conn, request_uuid, check_expiry=True),
        request_id=request_id,
    )


def handle_execute_request(config: Config, request_id: str) -> dict[str, Any]:
    """
    Handle execute_request tool call.

    Executes an approved, unexpired request once or returns its stored result. The reply
    is produced only after the transaction has committed.
    """
    try:
        request_uuid = UUID(request_id)
    except ValueError:
        return _malformed_id(config, "execute_request", request_id)

    # SERIALIZABLE isolation for execution
    return _run(
        config,
        "execute_request",
        lambda conn: execute_request(conn, request_uuid),
        isolation_level="SERIALIZABLE",
        request_id=request_id,
    )


# Placeholders until implemented (E1-P6).
TOOL_SCHEMAS: dict[str, dict[str, Any]] = {}


def handle_tool_call(config: Config, name: str, arguments: Any) -> dict[str, Any]:
    """Validate the whole argument object, then dispatch to the tool handler."""
    raise NotImplementedError("handle_tool_call")
