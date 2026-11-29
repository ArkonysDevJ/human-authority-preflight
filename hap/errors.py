"""
Error handling and sanitization for HAP.

Enforces GF-INV-10: Errors returned to agents reveal no database details,
paths or credentials.
"""

import logging

logger = logging.getLogger(__name__)


INDETERMINATE_REASON = "indeterminate: read the request with get_request"


class HAPError(Exception):
    """Base exception for HAP errors."""

    pass


class ValidationError(HAPError):
    """Validation error (parameters, operation, etc)."""

    pass


class NotFoundError(HAPError):
    """Resource not found."""

    pass


class RejectedError(HAPError):
    """Request rejected (not approved, expired, etc)."""

    pass


class DatabaseError(HAPError):
    """Database operation failed. ``sqlstate`` keeps the driver category (never shown)."""

    def __init__(self, message: str = "", sqlstate: str | None = None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


class IndeterminateError(HAPError):
    """Cannot determine whether operation succeeded."""

    pass


class RolledBackError(HAPError):
    """The transaction was rolled back and the rollback was confirmed: no effect."""

    def __init__(self, message: str = "", *, lock_timeout: bool = False) -> None:
        super().__init__(message)
        self.lock_timeout = lock_timeout


def sanitize_error(exc: Exception, context: str = "") -> str:
    """
    Sanitize error for agent consumption.

    Returns generic error message with no internal details.
    Logs full error details internally.

    Args:
        exc: Exception to sanitize
        context: Context string for logging

    Returns:
        Generic error message safe for agent
    """
    # Log full details internally
    logger.error(f"Error in {context}: {type(exc).__name__}: {exc}", exc_info=True)

    # Return generic message based on error type
    if isinstance(exc, ValidationError):
        return "invalid parameters"
    elif isinstance(exc, NotFoundError):
        return "request not found"
    elif isinstance(exc, RejectedError):
        return str(exc)  # RejectedError messages are already sanitized
    elif isinstance(exc, IndeterminateError):
        return "indeterminate"
    elif isinstance(exc, RolledBackError):
        return "rolled back"
    else:
        # Generic error for everything else
        return "operation failed"


def generic_rejection(reason: str) -> str:
    """
    Return a generic rejection reason.

    Valid rejection reasons (no internal details):
    - "invalid operation"
    - "invalid parameters"
    - "request not found"
    - "not approved"
    - "expired"
    - "denied"

    Args:
        reason: Generic reason code

    Returns:
        Sanitized rejection reason
    """
    valid_reasons = {
        "invalid operation",
        "invalid parameters",
        "request not found",
        "not approved",
        "expired",
        "denied",
    }

    if reason not in valid_reasons:
        logger.warning(f"Unknown rejection reason: {reason}")
        return "operation failed"

    return reason
