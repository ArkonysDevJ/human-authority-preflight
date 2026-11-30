"""
Executor logic for HAP operations.

Handles request creation, retrieval and execution with proper transaction
semantics, approval consumption and rollback detection.

A domain outcome (rejection, unknown request, invalid input) is a normal result: its
record is written and the caller commits it. Database failures are not caught here;
they abort the transaction and are classified by ``hap.db.transaction``.
"""

import logging
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from hap.catalog import extract_target
from hap.config import Config
from hap.db import execute_command, execute_query
from hap.models import (
    Outcome,
    RequestModel,
    RequestStatus,
    build_rejection,
    build_reply,
    build_response,
)
from hap.validation import validate_operation, validate_params

logger = logging.getLogger(__name__)

# Bounded waits (E1-P4). The request row lock is the contention point. Later waits are
# longer so that a lock held past the deadline is still decided by the deadline check.
REQUEST_LOCK_TIMEOUT_MS = 3000
EFFECT_LOCK_TIMEOUT_MS = 30000
# The follow-up record after a rollback waits at most this long for a row lock (E1-P7).
FOLLOW_UP_LOCK_TIMEOUT_MS = 2000


def _set_lock_timeout(conn: Connection[dict[str, Any]], milliseconds: int) -> None:
    """Set the transaction-local lock timeout (a SELECT, not a SET statement)."""
    execute_query(
        conn, "SELECT set_config('lock_timeout', %s, true)", (f"{milliseconds}ms",)
    )


def record_orphan(conn: Connection[dict[str, Any]], request_id: str, operation: str) -> None:
    """Record an invocation that has no request. Failures propagate (never silenced)."""
    execute_command(
        conn,
        """
        INSERT INTO hap.orphan_invocations (request_id, operation, outcome)
        VALUES (%s, %s, %s)
        """,
        (request_id, operation[:128], Outcome.REJECTED.value),
    )


def _record_history(
    conn: Connection[dict[str, Any]], request_id: Any, operation: str, outcome: Outcome
) -> None:
    execute_command(
        conn,
        """
        INSERT INTO hap.invocation_history (request_id, operation, outcome)
        VALUES (%s, %s, %s)
        """,
        (str(request_id), operation, outcome.value),
    )


def _not_found(conn: Connection[dict[str, Any]], request_id: str) -> dict[str, Any]:
    """Record an orphan invocation and return the rejection (committed by the caller)."""
    record_orphan(conn, request_id, "")
    return build_rejection("request not found", request_id=request_id)


def _reply(request: dict[str, Any], outcome: Outcome, reason: str | None = None) -> dict[str, Any]:
    """The public reply for an existing request row."""
    return build_reply(
        outcome.value,
        request_id=str(request["request_id"]),
        operation=request["operation"],
        params=request["params"],
        status=request["status"],
        created_at=request["created_at"].isoformat(),
        expires_at=request["expires_at"].isoformat(),
        result=request["result"] if outcome in (Outcome.REPLAYED, Outcome.READ) else None,
        reason=reason,
    )


def _reject(
    conn: Connection[dict[str, Any]], request: dict[str, Any], reason: str
) -> dict[str, Any]:
    """Record a rejection of an existing request and return it as a normal result."""
    _record_history(conn, request["request_id"], request["operation"], Outcome.REJECTED)
    return _reply(request, Outcome.REJECTED, reason)


def record_rollback(
    conn: Connection[dict[str, Any]], request_id: str, observed: dict[str, str | None]
) -> str | None:
    """
    Record, in a new transaction, an invocation whose own transaction was rolled back.

    The first statement sets a transaction-local lock bound, so a write that must wait for
    a row lock (the history insert takes ``FOR KEY SHARE`` on the request row through the
    foreign key) cannot wait without limit. The status read before the write is stored in
    ``observed`` so the caller can report it even if the write fails.

    Returns the status the request currently has (None when it does not exist).
    """
    _set_lock_timeout(conn, FOLLOW_UP_LOCK_TIMEOUT_MS)
    rows = execute_query(
        conn, "SELECT status, operation FROM hap.requests WHERE request_id = %s", (request_id,)
    )
    observed["status"] = str(rows[0]["status"]) if rows else None
    if not rows:
        execute_command(
            conn,
            """
            INSERT INTO hap.orphan_invocations (request_id, operation, outcome)
            VALUES (%s, %s, %s)
            """,
            (request_id, "", Outcome.ROLLED_BACK.value),
        )
        return None
    _record_history(conn, request_id, rows[0]["operation"], Outcome.ROLLED_BACK)
    return str(rows[0]["status"])


def create_request(
    conn: Connection[dict[str, Any]],
    config: Config,
    operation: str,
    params: dict[str, Any],
    request_id: UUID | None = None,
) -> dict[str, Any]:
    """
    Create a new pending request.

    Args:
        conn: Database connection (as hap_executor)
        config: HAP configuration
        operation: Operation name
        params: Operation parameters
        request_id: Identifier to use; generated when omitted. The handler passes one so
            it can name the request if the commit result is unknown.

    Returns:
        Response dictionary. Invalid input yields a rejection, recorded as an orphan
        invocation; no request is created.
    """
    # Invalid input is a domain rejection: no request, an orphan record, committed.
    try:
        validate_operation(operation)
        validate_params(operation, params)
        target = extract_target(operation, params)
    except Exception as e:
        logger.warning("Request validation failed (%s)", type(e).__name__)
        record_orphan(conn, str(uuid4()), str(operation))
        return build_rejection("invalid input")

    # The request id is generated before the insert so that a caller can reconcile with
    # get_request if the commit result is unknown. Both timestamps come from the database
    # clock at insertion; Python computes neither.
    request_id = request_id or uuid4()
    rows = execute_query(
        conn,
        """
        WITH t AS (SELECT clock_timestamp() AS ts)
        INSERT INTO hap.requests
        (request_id, operation, params, target, status, created_at, expires_at, outcome, result)
        SELECT %s, %s, %s, %s, %s, t.ts, t.ts + (%s::int * INTERVAL '1 second'), %s, NULL
        FROM t
        RETURNING created_at, expires_at
        """,
        (
            str(request_id),
            operation,
            Jsonb(params),
            target,
            RequestStatus.PENDING.value,
            config.request_ttl_seconds,
            Outcome.CREATED.value,
        ),
    )
    created_at = rows[0]["created_at"]
    expires_at = rows[0]["expires_at"]

    _record_history(conn, request_id, operation, Outcome.CREATED)

    request = RequestModel(
        request_id=request_id,
        operation=operation,
        params=params,
        target=target,
        status=RequestStatus.PENDING,
        created_at=created_at,
        expires_at=expires_at,
        result=None,
        outcome=Outcome.CREATED,
    )

    return build_response(request)


def get_request(
    conn: Connection[dict[str, Any]], request_id: UUID, check_expiry: bool = True
) -> dict[str, Any]:
    """
    Get request by ID, optionally checking and updating expiry.

    An unknown request is a rejection recorded as an orphan invocation.

    Args:
        conn: Database connection (as hap_executor)
        request_id: Request UUID
        check_expiry: Whether to check and update expiry status

    Returns:
        Response dictionary
    """
    _set_lock_timeout(conn, REQUEST_LOCK_TIMEOUT_MS)
    rows = execute_query(
        conn,
        "SELECT * FROM hap.requests WHERE request_id = %s",
        (str(request_id),),
    )

    if not rows:
        return _not_found(conn, str(request_id))

    request = rows[0]

    # Check expiry if requested and status allows
    if check_expiry and request["status"] in ("pending", "approved"):
        now_rows = execute_query(conn, "SELECT clock_timestamp() AS now")
        now = now_rows[0]["now"]

        if now >= request["expires_at"]:
            execute_command(
                conn,
                """
                UPDATE hap.requests
                SET status = %s, outcome = %s, updated_at = NOW()
                WHERE request_id = %s AND status IN ('pending', 'approved')
                """,
                (RequestStatus.EXPIRED.value, Outcome.EXPIRED.value, str(request_id)),
            )
            rows = execute_query(
                conn,
                "SELECT * FROM hap.requests WHERE request_id = %s",
                (str(request_id),),
            )
            request = rows[0]

    _record_history(conn, request_id, request["operation"], Outcome.READ)
    return _reply(request, Outcome.READ)


def execute_request(conn: Connection[dict[str, Any]], request_id: UUID) -> dict[str, Any]:
    """
    Execute an approved request.

    Implements GF-INV-02 through GF-INV-05: approval checking, binding,
    atomic consumption, and deadline enforcement. Every rejection is a normal result:
    its history row and any status transition are committed by the caller.

    Args:
        conn: Database connection (as hap_executor)
        request_id: Request UUID

    Returns:
        Response dictionary (executed, replayed or rejected)
    """
    # Bounded wait on the request row: contention is not absence.
    _set_lock_timeout(conn, REQUEST_LOCK_TIMEOUT_MS)
    rows = execute_query(
        conn,
        "SELECT * FROM hap.requests WHERE request_id = %s FOR UPDATE",
        (str(request_id),),
    )

    if not rows:
        return _not_found(conn, str(request_id))

    request = rows[0]
    operation = request["operation"]
    target = request["target"]
    status = request["status"]

    if status == "executed":
        _record_history(conn, request_id, operation, Outcome.REPLAYED)
        return _reply(request, Outcome.REPLAYED)

    if status in ("denied", "expired", "failed"):
        return _reject(conn, request, status)

    if status != "approved":
        # Pending: the deadline may have passed; record the expiry lazily.
        now_rows = execute_query(conn, "SELECT clock_timestamp() AS now")
        if now_rows[0]["now"] >= request["expires_at"]:
            return _record_expired(conn, request)
        return _reject(conn, request, "not approved")

    # Later waits are longer; the deadline check after the last lock decides.
    _set_lock_timeout(conn, EFFECT_LOCK_TIMEOUT_MS)

    # Check approval (composite FK enforces binding - GF-INV-03)
    approval_rows = execute_query(
        conn,
        """
        SELECT * FROM hap.approvals
        WHERE request_id = %s AND operation = %s AND target = %s AND NOT consumed
        FOR UPDATE
        """,
        (str(request_id), operation, target),
    )

    if not approval_rows or not approval_rows[0]["approved"]:
        return _reject(conn, request, "not approved")

    approval = approval_rows[0]

    # Lock resource
    resource_rows = execute_query(
        conn,
        "SELECT * FROM hap.resource WHERE counter_name = %s FOR UPDATE",
        (target,),
    )

    if not resource_rows:
        return _reject(conn, request, "unavailable")

    resource = resource_rows[0]

    # Authorizing check (GF-INV-05): after the last lock relevant to the effect and
    # immediately before the effect, on the database clock. Expired when now >= expires_at.
    now_rows = execute_query(conn, "SELECT clock_timestamp() AS now")
    if now_rows[0]["now"] >= request["expires_at"]:
        return _record_expired(conn, request)

    # Apply effect (increment)
    new_value = resource["counter_value"] + 1
    execute_command(
        conn,
        "UPDATE hap.resource SET counter_value = %s, updated_at = NOW() WHERE counter_name = %s",
        (new_value, target),
    )

    # Mark approval consumed (GF-INV-04: atomic with effect)
    execute_command(
        conn,
        "UPDATE hap.approvals SET consumed = TRUE, consumed_at = NOW() WHERE approval_id = %s",
        (approval["approval_id"],),
    )

    # Store result
    result = {"counter": target, "new_value": new_value}
    execute_command(
        conn,
        """
        UPDATE hap.requests
        SET status = %s, result = %s, outcome = %s, updated_at = NOW()
        WHERE request_id = %s
        """,
        (RequestStatus.EXECUTED.value, Jsonb(result), Outcome.EXECUTED.value, str(request_id)),
    )

    _record_history(conn, request_id, operation, Outcome.EXECUTED)

    return build_reply(
        Outcome.EXECUTED.value,
        request_id=str(request["request_id"]),
        operation=request["operation"],
        params=request["params"],
        status=RequestStatus.EXECUTED.value,
        created_at=request["created_at"].isoformat(),
        expires_at=request["expires_at"].isoformat(),
        result=result,
    )


def _record_expired(conn: Connection[dict[str, Any]], request: dict[str, Any]) -> dict[str, Any]:
    """
    Record ``expired`` lazily and return a rejection that the caller commits.

    The reply is returned, not raised, so the record is committed with the transaction.
    The approval stays unconsumed and no effect was applied.
    """
    request_id = request["request_id"]
    execute_command(
        conn,
        """
        UPDATE hap.requests
        SET status = %s, outcome = %s, updated_at = NOW()
        WHERE request_id = %s
        """,
        (RequestStatus.EXPIRED.value, Outcome.EXPIRED.value, str(request_id)),
    )
    _record_history(conn, request_id, request["operation"], Outcome.REJECTED)
    expired = dict(request)
    expired["status"] = RequestStatus.EXPIRED.value
    return _reply(expired, Outcome.REJECTED, "expired")
