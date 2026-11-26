"""
Parameter validation against catalog schemas.
"""

from typing import Any

import jsonschema

from hap.catalog import get_operation
from hap.errors import ValidationError


def validate_operation(operation: str) -> None:
    """
    Validate that operation exists in catalog.

    Args:
        operation: Operation name

    Raises:
        ValidationError: If operation not in catalog
    """
    if not get_operation(operation):
        raise ValidationError(f"Unknown operation: {operation}")


def validate_params(operation: str, params: dict[str, Any]) -> None:
    """
    Validate parameters against operation's schema.

    Args:
        operation: Operation name
        params: Parameters to validate

    Raises:
        ValidationError: If params don't match schema
    """
    op_def = get_operation(operation)
    if not op_def:
        raise ValidationError(f"Unknown operation: {operation}")

    schema = op_def.get("params_schema")
    if not schema:
        raise ValidationError(f"No schema defined for operation: {operation}")

    try:
        jsonschema.validate(instance=params, schema=schema)
    except jsonschema.ValidationError as e:
        # Sanitize error message - don't expose internal schema details
        raise ValidationError(f"Invalid parameters for {operation}") from e
    except jsonschema.SchemaError as e:
        # Schema itself is invalid - this is an internal error
        raise ValidationError(f"Invalid schema for {operation}") from e
