"""
MCP tool implementations for HAP.

Each handler runs its operation in one transaction and builds the reply only after the
commit. Domain outcomes (rejections) are normal results that the transaction commits.
Database failures are classified by phase: ``rolled_back`` when the rollback is
confirmed, ``indeterminate`` when the result cannot be known.

Every reply has the nine public fields (see ``hap.models.build_reply``). Only reasons
from the closed list reach the agent; diagnostics go to the log by exception type.
"""

import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import jsonschema
from psycopg import Connection

from hap.catalog import CATALOG
from hap.config import Config
from hap.db import get_connection, transaction
from hap.errors import (
    INDETERMINATE_REASON,
    IndeterminateError,
    RolledBackError,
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

    The write is bounded (``FOLLOW_UP_LOCK_TIMEOUT_MS``). Returns ``(recorded, status)``.
    When the record fails for any reason, ``recorded`` is False and ``status`` is what the
    follow-up read before the failure, or None; a failure here never changes the outcome
    of the confirmed rollback and is visible in the reply reason, never silent.
    """
    if request_id is None:
        return False, None
    observed: dict[str, str | None] = {"status": None}
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn):
                status = record_rollback(conn, request_id, observed)
        return True, status
    except Exception as e:
        logger.error("Follow-up record failed (%s)", type(e).__name__)
        return False, observed["status"]


def _failure(
    exc: Exception,
    tool: str,
    config: Config,
    request_id: str | None = None,
    attempted: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build the reply for a failed operation.

    Args:
        attempted: Response computed inside the transaction before a failed commit, if any
    """
    # Diagnostics go to the log by exception type only; never the message text.
    logger.error("Tool %s failed (%s)", tool, type(exc).__name__)
    if isinstance(exc, IndeterminateError):
        # No claim about the status. The id lets the caller reconcile with get_request.
        return build_rejection(
            INDETERMINATE_REASON, request_id, outcome="indeterminate", status=None
        )
    if isinstance(exc, RolledBackError):
        if tool == "request_operation":
            # DN-32: no request exists after a confirmed rollback of creation, so there is
            # no request_id and no status; the outcome is rolled_back, not rejected.
            return build_rejection("rolled back", None, outcome="rolled_back", status=None)
        recorded, current = _follow_up(config, request_id)
        status: str | None = None
        if tool == "execute_request":
            if attempted is not None:
                # The status before the call; a replay changed nothing but history.
                status = "executed" if attempted.get("outcome") == "replayed" else "approved"
            else:
                status = current
        return build_rejection(
            "rolled back" if recorded else NOT_RECORDED,
            request_id,
            outcome="rolled_back",
            status=status,
        )
    # Anything else (connection, configuration, unexpected error): nothing is claimed.
    return build_rejection("unavailable", None if tool == "request_operation" else request_id)


def _run(
    config: Config,
    tool: str,
    work: Callable[[Connection[dict[str, Any]]], dict[str, Any]],
    *,
    isolation_level: str = "READ COMMITTED",
    request_id: str | None = None,
) -> dict[str, Any]:
    """Run ``work`` in one transaction and return its reply only after the commit."""
    attempted: dict[str, Any] | None = None
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn, isolation_level=isolation_level):
                attempted = work(conn)
        return attempted
    except Exception as e:
        return _failure(e, tool, config, request_id=request_id, attempted=attempted)


def _malformed_id(config: Config, tool: str) -> dict[str, Any]:
    """Record an invocation whose request id is not a UUID, then reject it.

    The malformed value is neither stored nor echoed.
    """

    def work(conn: Connection[dict[str, Any]]) -> dict[str, Any]:
        record_orphan(conn, NIL_UUID, tool)
        return build_rejection("invalid request id")

    return _run(config, tool, work)


def _invalid_input(config: Config, tool: str, arguments: Any) -> dict[str, Any]:
    """Record an invocation with undeclared, missing or mistyped arguments, then reject it.

    It is recorded under a generated UUID with the offered operation name when there is
    one (E1-P4 convention), otherwise the tool name. Nothing else is stored or echoed.
    """
    offered = arguments.get("operation") if isinstance(arguments, dict) else None
    label = offered if isinstance(offered, str) and offered else tool

    def work(conn: Connection[dict[str, Any]]) -> dict[str, Any]:
        record_orphan(conn, str(uuid4()), label)
        return build_rejection("invalid input")

    return _run(config, tool, work)


def _request_operation_schema() -> dict[str, Any]:
    """
    Build the ``request_operation`` input schema from the operation catalog.

    ``operation`` is one of the catalog names. For each operation, its own ``params_schema``
    (the catalog object itself, not a copy) applies when ``operation`` equals that name
    (JSON Schema 2020-12 ``if``/``then``). Nothing about an operation is written here.
    """
    return {
        "type": "object",
        "properties": {
            "operation": {"type": "string", "enum": sorted(CATALOG)},
            "params": {"type": "object"},
        },
        "required": ["operation", "params"],
        "additionalProperties": False,
        "allOf": [
            {
                "if": {
                    "properties": {"operation": {"const": name}},
                    "required": ["operation"],
                },
                "then": {"properties": {"params": CATALOG[name]["params_schema"]}},
            }
            for name in sorted(CATALOG)
        ],
    }


# Tool input schemas (all declare additionalProperties: false per section 4.2). The same
# objects are published by the server and enforced by ``handle_tool_call``. The catalog is
# declared in the ``request_operation`` schema; request creation still validates it again.
REQUEST_OPERATION_SCHEMA: dict[str, Any] = _request_operation_schema()

GET_REQUEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "request_id": {"type": "string", "format": "uuid"},
    },
    "required": ["request_id"],
    "additionalProperties": False,
}

EXECUTE_REQUEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "request_id": {"type": "string", "format": "uuid"},
    },
    "required": ["request_id"],
    "additionalProperties": False,
}

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "request_operation": REQUEST_OPERATION_SCHEMA,
    "get_request": GET_REQUEST_SCHEMA,
    "execute_request": EXECUTE_REQUEST_SCHEMA,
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
    )


def handle_get_request(config: Config, request_id: str) -> dict[str, Any]:
    """Handle get_request tool call: current state, lazily recording expiry."""
    try:
        request_uuid = UUID(request_id)
    except ValueError:
        return _malformed_id(config, "get_request")

    return _run(
        config,
        "get_request",
        lambda conn: get_request(conn, request_uuid, check_expiry=True),
        request_id=str(request_uuid),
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
        return _malformed_id(config, "execute_request")

    # SERIALIZABLE isolation for execution
    return _run(
        config,
        "execute_request",
        lambda conn: execute_request(conn, request_uuid),
        isolation_level="SERIALIZABLE",
        request_id=str(request_uuid),
    )


def handle_tool_call(config: Config, name: str, arguments: Any) -> dict[str, Any]:
    """
    Validate the whole argument object against the published schema, then dispatch.

    Unknown keys, missing required keys and wrong types are rejected before any dispatch;
    a rejected input creates no request and is recorded as an orphan invocation.
    """
    schema = TOOL_SCHEMAS.get(name)
    if schema is None:
        # No tool to attribute the call to: nothing to record.
        return build_rejection("invalid input")
    if not jsonschema.Draft202012Validator(schema).is_valid(arguments):
        return _invalid_input(config, name, arguments)

    if name == "request_operation":
        return handle_request_operation(config, arguments["operation"], arguments["params"])
    if name == "get_request":
        return handle_get_request(config, arguments["request_id"])
    return handle_execute_request(config, arguments["request_id"])
