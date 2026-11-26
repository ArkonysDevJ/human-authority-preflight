"""
Operation catalog for E1.

Defines available operations, their parameter schemas and failure modes.
"""

from typing import Any


# E1 catalog: one operation (increment) with counter parameter
CATALOG: dict[str, dict[str, Any]] = {
    "increment": {
        "params_schema": {
            "type": "object",
            "properties": {"counter": {"type": "string", "enum": ["A", "B"]}},
            "required": ["counter"],
            "additionalProperties": False,
        },
        "permanent_failures": [],  # No permanent failures for increment in E1
    }
}


def get_operation(operation: str) -> dict[str, Any] | None:
    """
    Look up operation in catalog.

    Args:
        operation: Operation name

    Returns:
        Operation definition or None if not found
    """
    return CATALOG.get(operation)


def extract_target(operation: str, params: dict[str, Any]) -> str:
    """
    Extract target from params for a given operation.

    Args:
        operation: Operation name
        params: Operation parameters

    Returns:
        Target identifier (e.g., counter name for increment)

    Raises:
        ValueError: If target cannot be extracted
    """
    if operation == "increment":
        counter = params.get("counter")
        if not counter:
            raise ValueError("Missing counter in params")
        return str(counter)

    raise ValueError(f"Unknown operation: {operation}")


def is_permanent_failure(operation: str, error_type: str) -> bool:
    """
    Check if an error type is a permanent failure for an operation.

    Args:
        operation: Operation name
        error_type: Error type identifier

    Returns:
        True if error is permanent, False if retryable
    """
    op_def = get_operation(operation)
    if not op_def:
        return False

    permanent = op_def.get("permanent_failures", [])
    return error_type in permanent
