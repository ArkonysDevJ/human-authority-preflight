"""
Data models for HAP requests, responses and state.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID


class RequestStatus(str, Enum):
    """Request status values."""

    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"
    EXECUTED = "executed"
    FAILED = "failed"


class Outcome(str, Enum):
    """Operation outcome values."""

    CREATED = "created"
    READ = "read"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"
    EXECUTED = "executed"
    REPLAYED = "replayed"
    REJECTED = "rejected"
    ROLLED_BACK = "rolled_back"
    INDETERMINATE = "indeterminate"


@dataclass
class RequestModel:
    """Internal request model."""

    request_id: UUID
    operation: str
    params: dict[str, Any]
    target: str
    status: RequestStatus
    created_at: datetime
    expires_at: datetime
    result: dict[str, Any] | None
    outcome: Outcome


@dataclass
class ResponseModel:
    """Standard response shape for all tools and CLI."""

    request_id: str
    operation: str
    params: dict[str, Any]
    status: str
    created_at: str
    expires_at: str
    result: dict[str, Any] | None
    outcome: str


# Closed list of reasons (E1-P6, DN-38). No other text reaches the agent.
REASONS: tuple[str, ...] = (
    "not approved",
    "denied",
    "expired",
    "failed",
    "request not found",
    "invalid request id",
    "invalid input",
    "rolled back",
    "rolled back; invocation not recorded",
    "indeterminate: read the request with get_request",
    "unavailable",
)

_STATUS_VALUES = frozenset(status.value for status in RequestStatus)


def build_reply(
    outcome: str,
    *,
    request_id: str | None = None,
    operation: str | None = None,
    params: dict[str, Any] | None = None,
    status: str | None = None,
    created_at: str | None = None,
    expires_at: str | None = None,
    result: dict[str, Any] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """
    Build the one public reply: exactly nine fields.

    A field that does not apply is ``None``. Never an empty string, never invented, never
    omitted. ``status`` is a request status or ``None``; ``reason`` is ``None`` or one of
    ``REASONS``.

    Raises:
        ValueError: If a value is outside the contract (a bug in the caller)
    """
    if status is not None and status not in _STATUS_VALUES:
        raise ValueError("status is not a request status")
    if reason is not None and reason not in REASONS:
        raise ValueError("reason is not in the closed list")
    for name, value in (
        ("request_id", request_id),
        ("operation", operation),
        ("created_at", created_at),
        ("expires_at", expires_at),
        ("outcome", outcome),
    ):
        if value is not None and value == "":
            raise ValueError(f"{name} is an empty string")
    return {
        "request_id": request_id,
        "operation": operation,
        "params": params,
        "status": status,
        "created_at": created_at,
        "expires_at": expires_at,
        "result": result,
        "outcome": outcome,
        "reason": reason,
    }


def build_response(request: RequestModel) -> dict[str, Any]:
    """
    Build the public reply for a request model (a success: ``reason`` is ``None``).

    Args:
        request: Internal request model
    """
    return build_reply(
        request.outcome.value,
        request_id=str(request.request_id),
        operation=request.operation,
        params=request.params,
        status=request.status.value,
        created_at=request.created_at.isoformat(),
        expires_at=request.expires_at.isoformat(),
        result=request.result,
    )


def build_rejection(
    reason: str,
    request_id: str | None = None,
    outcome: str = "rejected",
    status: str | None = None,
) -> dict[str, Any]:
    """
    Build the reply for an operation that concerns no existing request, or one whose
    request state is not known to the caller.

    Only ``request_id`` can be echoed, and only when it is a well-formed identifier.

    Args:
        reason: One of ``REASONS``
        request_id: Identifier to report, or ``None``
        outcome: ``rejected``, ``rolled_back`` or ``indeterminate``
        status: A request status, or ``None`` when no claim may be made
    """
    return build_reply(outcome, request_id=request_id, status=status, reason=reason)
