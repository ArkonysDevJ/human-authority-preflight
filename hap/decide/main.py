"""
Decision CLI for approving or denying requests.
"""

import json
import sys
from typing import Any
from uuid import UUID

from psycopg import Connection

from hap.config import load_startup_config
from hap.db import execute_command, execute_query, get_connection, transaction
from hap.errors import INDETERMINATE_REASON, IndeterminateError, RolledBackError
from hap.models import Outcome, RequestStatus, build_rejection


def decide() -> int:
    """
    Approve or deny a request.

    Usage:
        python -m hap.decide approve <request_id>
        python -m hap.decide deny <request_id>

    Returns:
        Exit code (0 for success, non-zero for failure)
    """
    if len(sys.argv) < 3:
        print("Usage: python -m hap.decide {approve|deny} <request_id>", file=sys.stderr)
        return 1

    action = sys.argv[1]
    request_id_str = sys.argv[2]

    if action not in ("approve", "deny"):
        print(f"Invalid action: {action}. Use 'approve' or 'deny'.", file=sys.stderr)
        return 1

    # Validate UUID
    try:
        request_id = UUID(request_id_str)
    except ValueError:
        print(f"Invalid request ID format: {request_id_str}", file=sys.stderr)
        return 1

    try:
        config = load_startup_config("hap_executor")
    except ValueError as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 1

    # Execute decision as hap_executor. The transaction owns the commit; nothing is
    # printed until it has committed.
    failure: str | None = None
    response: dict[str, Any] | None = None
    prior: list[str] = []
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn):
                failure, response = _decide_in_transaction(conn, request_id, action, prior)
    except IndeterminateError:
        # No claim about the status: null, never stored.
        reply = build_rejection(
            INDETERMINATE_REASON,
            request_id=str(request_id),
            outcome="indeterminate",
            status=None,
        )
        print(json.dumps(reply), file=sys.stderr)
        return 1
    except RolledBackError:
        # Confirmed rollback: the status is the one the request had before the decision.
        reply = build_rejection(
            "rolled back",
            request_id=str(request_id),
            outcome="rolled_back",
            status=prior[0] if prior else None,
        )
        print(json.dumps(reply), file=sys.stderr)
        return 1
    except Exception:
        print(json.dumps({"error": "decision failed"}), file=sys.stderr)
        return 1

    if failure is not None or response is None:
        print(json.dumps({"error": failure or "decision failed"}), file=sys.stderr)
        return 1

    print(json.dumps(response))
    return 0


def _decide_in_transaction(
    conn: Connection[dict[str, Any]], request_id: UUID, action: str, prior: list[str]
) -> tuple[str | None, dict[str, Any] | None]:
    """
    Record the decision inside an open transaction.

    Returns:
        ``(error message, None)`` when the request cannot be decided, or
        ``(None, response)``. The caller prints only after the transaction committed.
    """
    # Lock request
    rows = execute_query(
        conn,
        "SELECT * FROM hap.requests WHERE request_id = %s FOR UPDATE",
        (str(request_id),),
    )

    if not rows:
        return f"Request not found: {request_id}", None

    request = rows[0]
    prior.append(request["status"])

    # Check status
    status = request["status"]
    if status in ("executed", "denied", "failed"):
        return f"Request already in terminal state: {status}", None

    # Check expiry
    now_rows = execute_query(conn, "SELECT clock_timestamp() AS now")
    now = now_rows[0]["now"]

    if now >= request["expires_at"]:
        # Update to expired
        execute_command(
            conn,
            "UPDATE hap.requests SET status = %s, outcome = %s WHERE request_id = %s",
            (RequestStatus.EXPIRED.value, Outcome.EXPIRED.value, str(request_id)),
        )
        return "Request has expired, cannot approve/deny", None

    # Insert approval/denial
    approved = action == "approve"
    execute_command(
        conn,
        """
        INSERT INTO hap.approvals
        (request_id, operation, target, approved, decided_at, consumed)
        VALUES (%s, %s, %s, %s, NOW(), FALSE)
        """,
        (str(request_id), request["operation"], request["target"], approved),
    )

    # Update request status
    new_status = RequestStatus.APPROVED if approved else RequestStatus.DENIED
    new_outcome = Outcome.APPROVED if approved else Outcome.DENIED

    execute_command(
        conn,
        """
        UPDATE hap.requests
        SET status = %s, outcome = %s, updated_at = NOW()
        WHERE request_id = %s
        """,
        (new_status.value, new_outcome.value, str(request_id)),
    )

    # Fetch updated request
    final_rows = execute_query(
        conn, "SELECT * FROM hap.requests WHERE request_id = %s", (str(request_id),)
    )
    final_request = final_rows[0]

    return None, {
        "request_id": str(final_request["request_id"]),
        "operation": final_request["operation"],
        "params": final_request["params"],
        "status": final_request["status"],
        "created_at": final_request["created_at"].isoformat(),
        "expires_at": final_request["expires_at"].isoformat(),
        "result": final_request["result"],
        "outcome": final_request["outcome"],
    }
