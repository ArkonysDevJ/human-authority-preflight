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


def build_response(request: RequestModel) -> dict[str, Any]:
    """
    Build standard response object from request model.

    Args:
        request: Internal request model

    Returns:
        Dictionary matching the standard response shape (§4.3)
    """
    return {
        "request_id": str(request.request_id),
        "operation": request.operation,
        "params": request.params,
        "status": request.status.value,
        "created_at": request.created_at.isoformat(),
        "expires_at": request.expires_at.isoformat(),
        "result": request.result,
        "outcome": request.outcome.value,
    }


def build_rejection(
    reason: str,
    request_id: str | None = None,
    operation: str = "",
    params: dict[str, Any] | None = None,
    outcome: str = "rejected",
    status: str | None = "rejected",
) -> dict[str, Any]:
    """
    Build rejection response.

    Args:
        reason: Generic rejection reason (no internal details)
        request_id: Optional request ID
        operation: Operation name (if known)
        params: Parameters (if known)
        outcome: Outcome value (``rejected``, ``rolled_back`` or ``indeterminate``)
        status: Status shown; ``None`` when no claim about the status may be made

    Returns:
        Rejection response dictionary
    """
    return {
        "request_id": request_id,
        "operation": operation,
        "params": params or {},
        "status": status,
        "created_at": "",
        "expires_at": "",
        "result": None,
        "outcome": outcome,
        "reason": reason,
    }


# Placeholders until implemented (E1-P6).
REASONS: tuple[str, ...] = ()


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
    """Build the nine-field public reply."""
    raise NotImplementedError("build_reply")
