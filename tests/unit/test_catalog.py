"""
Unit tests for catalog operations.
"""

import pytest

from hap.catalog import extract_target, get_operation, is_permanent_failure


def test_get_operation_known() -> None:
    """Test operation lookup for known operation."""
    op = get_operation("increment")
    assert op is not None
    assert "params_schema" in op
    assert "permanent_failures" in op


def test_get_operation_unknown() -> None:
    """Test operation lookup for unknown operation."""
    op = get_operation("nonexistent")
    assert op is None


def test_catalog_schema_structure() -> None:
    """Test increment operation has correct schema structure."""
    op = get_operation("increment")
    assert op is not None

    schema = op["params_schema"]
    assert schema["type"] == "object"
    assert "counter" in schema["properties"]
    assert schema["properties"]["counter"]["enum"] == ["A", "B"]
    assert schema["required"] == ["counter"]
    assert schema["additionalProperties"] is False


def test_permanent_failure_declarations() -> None:
    """Test permanent failure declarations for increment."""
    op = get_operation("increment")
    assert op is not None
    assert op["permanent_failures"] == []


def test_extract_target_increment_a() -> None:
    """Test target extraction for counter A."""
    target = extract_target("increment", {"counter": "A"})
    assert target == "A"


def test_extract_target_increment_b() -> None:
    """Test target extraction for counter B."""
    target = extract_target("increment", {"counter": "B"})
    assert target == "B"


def test_extract_target_missing_counter() -> None:
    """Test target extraction fails with missing counter."""
    with pytest.raises(ValueError, match="Missing counter"):
        extract_target("increment", {})


def test_extract_target_unknown_operation() -> None:
    """Test target extraction fails for unknown operation."""
    with pytest.raises(ValueError, match="Unknown operation"):
        extract_target("unknown", {"counter": "A"})


def test_is_permanent_failure_increment() -> None:
    """Test no permanent failures for increment operation."""
    # Increment has no permanent failures in E1
    assert not is_permanent_failure("increment", "any_error")
    assert not is_permanent_failure("increment", "another_error")


def test_is_permanent_failure_unknown_operation() -> None:
    """Test permanent failure check for unknown operation."""
    result = is_permanent_failure("unknown", "some_error")
    assert result is False
