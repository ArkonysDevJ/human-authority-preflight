"""
Decision CLI for approving or denying requests.

The CLI connects as ``hap_decider``, which has no table privilege. Its only action is to
call ``hap.decide_request``; the function checks the status and the deadline on the
database clock and records the decision in one transaction.
"""

import json
import sys
from typing import Any
from uuid import UUID

from hap.config import load_startup_config
from hap.db import execute_query, get_connection, transaction
from hap.errors import INDETERMINATE_REASON, IndeterminateError, RolledBackError
from hap.models import build_rejection

DECIDER_ROLE = "hap_decider"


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
        config = load_startup_config(DECIDER_ROLE)
    except ValueError as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 1

    # The transaction owns the commit; nothing is printed until it has committed.
    decision: dict[str, Any] | None = None
    try:
        with get_connection(config, DECIDER_ROLE) as conn:
            with transaction(conn):
                rows = execute_query(
                    conn,
                    "SELECT hap.decide_request(%s, %s) AS decision",
                    (str(request_id), action == "approve"),
                )
                decision = rows[0]["decision"]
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
        # Confirmed rollback. The status is only known when the function had already
        # returned a recorded decision, which implies the request was pending.
        recorded = decision is not None and decision.get("decision") == "recorded"
        reply = build_rejection(
            "rolled back",
            request_id=str(request_id),
            outcome="rolled_back",
            status="pending" if recorded else None,
        )
        print(json.dumps(reply), file=sys.stderr)
        return 1
    except Exception:
        print(json.dumps({"error": "decision failed"}), file=sys.stderr)
        return 1

    if decision is None or decision.get("decision") != "recorded":
        reason = decision.get("reason") if decision else None
        print(json.dumps({"error": reason or "decision failed"}), file=sys.stderr)
        return 1

    print(json.dumps(decision["request"]))
    return 0
