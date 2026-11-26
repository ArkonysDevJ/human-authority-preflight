"""
Executor logic for HAP operations.

Handles request creation, retrieval and execution with proper transaction
semantics, approval consumption and rollback detection.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection

from hap.catalog import extract_target, get_operation
from hap.config import Config
from hap.db import execute_command, execute_query
from hap.errors import IndeterminateError, NotFoundError, RejectedError
from hap.models import Outcome, RequestModel, RequestStatus, build_rejection, build_response
from hap.validation import validate_operation, validate_params

logger = logging.getLogger(__name__)


def create_request(
    conn: Connection[dict[str, Any]],
    config: Config,
    operation: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    """
    Create a new pending request.

    Args:
        conn: Database connection (as hap_executor)
        config: HAP configuration
        operation: Operation name
        params: Operation parameters

    Returns:
        Response dictionary

    Raises:
        RejectedError: If operation or params invalid
    """
    # Validate operation and params
    try:
        validate_operation(operation)
        validate_params(operation, params)
    except Exception as e:
        logger.warning(f"Request validation failed: {e}")
        raise RejectedError("invalid parameters") from e

    # Extract target
    try:
        target = extract_target(operation, params)
    except ValueError as e:
        logger.warning(f"Target extraction failed: {e}")
        raise RejectedError("invalid parameters") from e

    # Calculate expiry
    ttl_seconds = config.request_ttl_seconds
    request_id = uuid4()
    created_at = datetime.now(timezone.utc)
    expires_at = created_at + timedelta(seconds=ttl_seconds)

    # Insert request
    execute_command(
        conn,
        """
        INSERT INTO hap.requests 
        (request_id, operation, params, target, status, created_at, expires_at, outcome, result)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NULL)
        """,
        (
            str(request_id),
            operation,
            params,
            target,
            RequestStatus.PENDING.value,
            created_at,
            expires_at,
            Outcome.CREATED.value,
        ),
    )

    # Record invocation
    execute_command(
        conn,
        """
        INSERT INTO hap.invocation_history (request_id, operation, outcome)
        VALUES (%s, %s, %s)
        """,
        (str(request_id), operation, Outcome.CREATED.value),
    )

    # Build response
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

    Args:
        conn: Database connection (as hap_executor for expiry check, hap_agent for read)
        request_id: Request UUID
        check_expiry: Whether to check and update expiry status

    Returns:
        Response dictionary

    Raises:
        NotFoundError: If request not found
    """
    rows = execute_query(
        conn,
        "SELECT * FROM hap.requests WHERE request_id = %s",
        (str(request_id),),
    )

    if not rows:
        # Record orphan invocation
        try:
            execute_command(
                conn,
                """
                INSERT INTO hap.orphan_invocations (request_id, operation, outcome)
                VALUES (%s, %s, %s)
                """,
                (str(request_id), "", Outcome.REJECTED.value),
            )
        except Exception as e:
            logger.warning(f"Failed to record orphan invocation: {e}")

        raise NotFoundError(f"Request not found: {request_id}")

    request = rows[0]

    # Check expiry if requested and status allows
    if check_expiry and request["status"] in ("pending", "approved"):
        now_rows = execute_query(conn, "SELECT NOW() as now")
        now = now_rows[0]["now"]

        if now > request["expires_at"]:
            # Update to expired
            execute_command(
                conn,
                """
                UPDATE hap.requests 
                SET status = %s, outcome = %s, updated_at = NOW()
                WHERE request_id = %s AND status IN ('pending', 'approved')
                """,
                (RequestStatus.EXPIRED.value, Outcome.EXPIRED.value, str(request_id)),
            )

            # Refresh request
            rows = execute_query(
                conn,
                "SELECT * FROM hap.requests WHERE request_id = %s",
                (str(request_id),),
            )
            request = rows[0]

    # Record invocation
    execute_command(
        conn,
        """
        INSERT INTO hap.invocation_history (request_id, operation, outcome)
        VALUES (%s, %s, %s)
        """,
        (str(request_id), request["operation"], Outcome.READ.value),
    )

    # Build response
    return {
        "request_id": str(request["request_id"]),
        "operation": request["operation"],
        "params": request["params"],
        "status": request["status"],
        "created_at": request["created_at"].isoformat(),
        "expires_at": request["expires_at"].isoformat(),
        "result": request["result"],
        "outcome": Outcome.READ.value,
    }


def execute_request(
    conn: Connection[dict[str, Any]], request_id: UUID
) -> dict[str, Any]:
    """
    Execute an approved request.

    Implements GF-INV-02 through GF-INV-05: approval checking, binding,
    atomic consumption, and deadline enforcement.

    Args:
        conn: Database connection (as hap_executor)
        request_id: Request UUID

    Returns:
        Response dictionary

    Raises:
        NotFoundError: If request not found
        RejectedError: If request not approved, expired, or denied
        IndeterminateError: If cannot determine commit status
    """
    # Lock request with NOWAIT (fail fast on contention)
    try:
        rows = execute_query(
            conn,
            "SELECT * FROM hap.requests WHERE request_id = %s FOR UPDATE NOWAIT",
            (str(request_id),),
        )
    except Exception as e:
        logger.warning(f"Failed to lock request {request_id}: {e}")
        # Record orphan invocation
        try:
            execute_command(
                conn,
                """
                INSERT INTO hap.orphan_invocations (request_id, operation, outcome)
                VALUES (%s, %s, %s)
                """,
                (str(request_id), "", Outcome.REJECTED.value),
            )
        except Exception:
            pass
        raise NotFoundError(f"Request not found: {request_id}") from e

    if not rows:
        # Record orphan
        try:
            execute_command(
                conn,
                """
                INSERT INTO hap.orphan_invocations (request_id, operation, outcome)
                VALUES (%s, %s, %s)
                """,
                (str(request_id), "", Outcome.REJECTED.value),
            )
        except Exception:
            pass
        raise NotFoundError(f"Request not found: {request_id}")

    request = rows[0]
    operation = request["operation"]
    target = request["target"]

    # Check status
    status = request["status"]

    if status == "executed":
        # Return stored result (replay)
        execute_command(
            conn,
            """
            INSERT INTO hap.invocation_history (request_id, operation, outcome)
            VALUES (%s, %s, %s)
            """,
            (str(request_id), operation, Outcome.REPLAYED.value),
        )

        return {
            "request_id": str(request["request_id"]),
            "operation": request["operation"],
            "params": request["params"],
            "status": request["status"],
            "created_at": request["created_at"].isoformat(),
            "expires_at": request["expires_at"].isoformat(),
            "result": request["result"],
            "outcome": Outcome.REPLAYED.value,
        }

    if status in ("denied", "expired", "failed"):
        execute_command(
            conn,
            """
            INSERT INTO hap.invocation_history (request_id, operation, outcome)
            VALUES (%s, %s, %s)
            """,
            (str(request_id), operation, Outcome.REJECTED.value),
        )
        raise RejectedError(status)

    if status != "approved":
        execute_command(
            conn,
            """
            INSERT INTO hap.invocation_history (request_id, operation, outcome)
            VALUES (%s, %s, %s)
            """,
            (str(request_id), operation, Outcome.REJECTED.value),
        )
        raise RejectedError("not approved")

    # Check deadline AFTER acquiring lock (GF-INV-05)
    now_rows = execute_query(conn, "SELECT NOW() as now")
    now = now_rows[0]["now"]

    if now > request["expires_at"]:
        # Expired during lock wait
        execute_command(
            conn,
            """
            UPDATE hap.requests 
            SET status = %s, outcome = %s, updated_at = NOW()
            WHERE request_id = %s
            """,
            (RequestStatus.EXPIRED.value, Outcome.EXPIRED.value, str(request_id)),
        )

        execute_command(
            conn,
            """
            INSERT INTO hap.invocation_history (request_id, operation, outcome)
            VALUES (%s, %s, %s)
            """,
            (str(request_id), operation, Outcome.REJECTED.value),
        )

        raise RejectedError("expired")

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
        execute_command(
            conn,
            """
            INSERT INTO hap.invocation_history (request_id, operation, outcome)
            VALUES (%s, %s, %s)
            """,
            (str(request_id), operation, Outcome.REJECTED.value),
        )
        raise RejectedError("not approved")

    approval = approval_rows[0]

    # Lock resource
    resource_rows = execute_query(
        conn,
        "SELECT * FROM hap.resource WHERE counter_name = %s FOR UPDATE",
        (target,),
    )

    if not resource_rows:
        execute_command(
            conn,
            """
            INSERT INTO hap.invocation_history (request_id, operation, outcome)
            VALUES (%s, %s, %s)
            """,
            (str(request_id), operation, Outcome.REJECTED.value),
        )
        raise RejectedError("resource not found")

    resource = resource_rows[0]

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
        (RequestStatus.EXECUTED.value, result, Outcome.EXECUTED.value, str(request_id)),
    )

    # Record invocation
    execute_command(
        conn,
        """
        INSERT INTO hap.invocation_history (request_id, operation, outcome)
        VALUES (%s, %s, %s)
        """,
        (str(request_id), operation, Outcome.EXECUTED.value),
    )

    # Return response
    return {
        "request_id": str(request["request_id"]),
        "operation": request["operation"],
        "params": request["params"],
        "status": RequestStatus.EXECUTED.value,
        "created_at": request["created_at"].isoformat(),
        "expires_at": request["expires_at"].isoformat(),
        "result": result,
        "outcome": Outcome.EXECUTED.value,
    }
