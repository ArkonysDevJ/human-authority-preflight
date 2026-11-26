"""
Unit tests for parameter validation.
"""

import pytest

from hap.errors import ValidationError
from hap.validation import validate_operation, validate_params


def test_validate_operation_known() -> None:
    """Test validation of known operation."""
    validate_operation("increment")  # Should not raise


def test_validate_operation_unknown() -> None:
    """Test validation of unknown operation raises error."""
    with pytest.raises(ValidationError, match="Unknown operation"):
        validate_operation("nonexistent")


def test_validate_params_valid_counter_a() -> None:
    """Test validation of valid params for counter A."""
    validate_params("increment", {"counter": "A"})  # Should not raise


def test_validate_params_valid_counter_b() -> None:
    """Test validation of valid params for counter B."""
    validate_params("increment", {"counter": "B"})  # Should not raise


def test_validate_params_invalid_counter_value() -> None:
    """Test validation rejects invalid counter value (not A or B)."""
    with pytest.raises(ValidationError, match="Invalid parameters"):
        validate_params("increment", {"counter": "C"})


def test_validate_params_extra_keys_rejected() -> None:
    """Test validation rejects extra keys (additionalProperties: false)."""
    with pytest.raises(ValidationError, match="Invalid parameters"):
        validate_params("increment", {"counter": "A", "extra": "value"})


def test_validate_params_missing_required_key() -> None:
    """Test validation rejects missing required key."""
    with pytest.raises(ValidationError, match="Invalid parameters"):
        validate_params("increment", {})


def test_validate_params_wrong_type() -> None:
    """Test validation rejects wrong type for counter."""
    with pytest.raises(ValidationError, match="Invalid parameters"):
        validate_params("increment", {"counter": 123})


def test_validate_params_unknown_operation() -> None:
    """Test validation fails for unknown operation."""
    with pytest.raises(ValidationError, match="Unknown operation"):
        validate_params("unknown", {"counter": "A"})
