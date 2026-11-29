"""
Decision CLI for approving or denying requests.

The CLI connects as ``hap_decider``, which has no table privilege. Its only action is to
call ``hap.decide_request``; the function checks the status and the deadline on the
database clock and records the decision in one transaction.

Every object printed has the nine public fields (``hap.models.build_reply``): on stdout
with exit 0 for a recorded decision, on stderr with exit 1 otherwise. Diagnostics are
never printed, only reasons from the closed list.
"""

import json
import sys
from typing import Any
from uuid import UUID

from hap.config import load_startup_config
from hap.db import execute_query, get_connection, transaction
from hap.errors import INDETERMINATE_REASON, IndeterminateError, RolledBackError
from hap.models import build_rejection, build_reply

DECIDER_ROLE = "hap_decider"
# Statuses that explain a refusal by themselves; any other status gives "invalid input".
_STATUS_REASONS = {"denied", "failed", "expired"}


def _fail(reply: dict[str, Any]) -> int:
    print(json.dumps(reply), file=sys.stderr)
    return 1


def _rejection(
    decision: dict[str, Any] | None, request_id: str
) -> dict[str, Any]:
    """Map a rejection returned by the function to the public shape."""
    reason = decision.get("reason") if decision else None
    request = decision.get("request") if decision else None
    if not isinstance(request, dict):
        request = None
    status = request.get("status") if request else None
    if reason == "request not found":
        public = "request not found"
    elif reason == "expired":
        public = "expired"
    elif reason == "not pending" and status in _STATUS_REASONS:
        public = str(status)
    elif reason == "not pending":
        public = "invalid input"
    else:
        return build_rejection("unavailable")
    if request is None:
        return build_rejection(public, request_id=request_id)
    return build_reply(
        "rejected",
        request_id=str(request["request_id"]),
        operation=request.get("operation"),
        params=request.get("params"),
        status=status,
        created_at=request.get("created_at"),
        expires_at=request.get("expires_at"),
        result=request.get("result"),
        reason=public,
    )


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
        return _fail(build_rejection("invalid input"))

    action = sys.argv[1]
    request_id_str = sys.argv[2]

    if action not in ("approve", "deny"):
        return _fail(build_rejection("invalid input"))

    # Validate UUID. A malformed value is neither echoed nor stored.
    try:
        request_id = UUID(request_id_str)
    except ValueError:
        return _fail(build_rejection("invalid request id"))

    try:
        config = load_startup_config(DECIDER_ROLE)
    except ValueError:
        # The message can name a path or a variable; it is not printed.
        return _fail(build_rejection("unavailable", request_id=str(request_id)))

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
        return _fail(
            build_rejection(
                INDETERMINATE_REASON,
                request_id=str(request_id),
                outcome="indeterminate",
                status=None,
            )
        )
    except RolledBackError:
        # Confirmed rollback. The status is only known when the function had already
        # returned a recorded decision, which implies the request was pending.
        recorded = decision is not None and decision.get("decision") == "recorded"
        return _fail(
            build_rejection(
                "rolled back",
                request_id=str(request_id),
                outcome="rolled_back",
                status="pending" if recorded else None,
            )
        )
    except Exception:
        return _fail(build_rejection("unavailable", request_id=str(request_id)))

    if decision is None or decision.get("decision") != "recorded":
        return _fail(_rejection(decision, str(request_id)))

    request = decision["request"]
    print(
        json.dumps(
            build_reply(
                request["outcome"],
                request_id=str(request["request_id"]),
                operation=request["operation"],
                params=request["params"],
                status=request["status"],
                created_at=request["created_at"],
                expires_at=request["expires_at"],
                result=request["result"],
            )
        )
    )
    return 0
