"""
Decision CLI for approving or denying requests.
"""

import json
import sys
from datetime import datetime, timezone
from uuid import UUID

from hap.config import load_config
from hap.db import execute_command, execute_query, get_connection, transaction
from hap.models import Outcome, RequestStatus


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
        config = load_config()
    except ValueError as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 1

    # Execute decision as hap_executor
    try:
        with get_connection(config, "hap_executor") as conn:
            with transaction(conn):
                # Lock request
                rows = execute_query(
                    conn,
                    "SELECT * FROM hap.requests WHERE request_id = %s FOR UPDATE",
                    (str(request_id),),
                )

                if not rows:
                    print(
                        json.dumps({"error": f"Request not found: {request_id}"}),
                        file=sys.stderr,
                    )
                    return 1

                request = rows[0]

                # Check status
                status = request["status"]
                if status in ("executed", "denied", "failed"):
                    print(
                        json.dumps(
                            {"error": f"Request already in terminal state: {status}"}
                        ),
                        file=sys.stderr,
                    )
                    return 1

                # Check expiry
                now_rows = execute_query(conn, "SELECT NOW() as now")
                now = now_rows[0]["now"]

                if now > request["expires_at"]:
                    # Update to expired
                    execute_command(
                        conn,
                        "UPDATE hap.requests SET status = %s, outcome = %s WHERE request_id = %s",
                        (RequestStatus.EXPIRED.value, Outcome.EXPIRED.value, str(request_id)),
                    )
                    print(
                        json.dumps({"error": "Request has expired, cannot approve/deny"}),
                        file=sys.stderr,
                    )
                    return 1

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

                # Build response
                response = {
                    "request_id": str(final_request["request_id"]),
                    "operation": final_request["operation"],
                    "params": final_request["params"],
                    "status": final_request["status"],
                    "created_at": final_request["created_at"].isoformat(),
                    "expires_at": final_request["expires_at"].isoformat(),
                    "result": final_request["result"],
                    "outcome": final_request["outcome"],
                }

                print(json.dumps(response))
                return 0

    except Exception as e:
        print(json.dumps({"error": "decision failed"}), file=sys.stderr)
        return 1
