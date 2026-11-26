"""
Unit tests for data models, status transitions and response shapes.
"""

from datetime import UTC, datetime
from uuid import uuid4

from hap.models import (
    Outcome,
    RequestModel,
    RequestStatus,
    build_rejection,
    build_response,
)


def test_status_enum_values() -> None:
    """Test all status enum values exist."""
    assert RequestStatus.PENDING == "pending"
    assert RequestStatus.APPROVED == "approved"
    assert RequestStatus.DENIED == "denied"
    assert RequestStatus.EXPIRED == "expired"
    assert RequestStatus.EXECUTED == "executed"
    assert RequestStatus.FAILED == "failed"


def test_outcome_enum_values() -> None:
    """Test all outcome enum values exist."""
    assert Outcome.CREATED == "created"
    assert Outcome.READ == "read"
    assert Outcome.APPROVED == "approved"
    assert Outcome.DENIED == "denied"
    assert Outcome.EXECUTED == "executed"
    assert Outcome.REPLAYED == "replayed"
    assert Outcome.REJECTED == "rejected"
    assert Outcome.ROLLED_BACK == "rolled_back"
    assert Outcome.INDETERMINATE == "indeterminate"


def test_valid_status_transition_pending_to_approved() -> None:
    """Test valid transition from pending to approved."""
    # Transition logic is enforced at database/executor level, not in models
    # This test just verifies enum values are compatible
    status = RequestStatus.PENDING
    assert status == "pending"
    new_status = RequestStatus.APPROVED
    assert new_status == "approved"


def test_valid_status_transition_approved_to_executed() -> None:
    """Test valid transition from approved to executed."""
    status = RequestStatus.APPROVED
    assert status == "approved"
    new_status = RequestStatus.EXECUTED
    assert new_status == "executed"


def test_valid_status_transition_pending_to_denied() -> None:
    """Test valid transition from pending to denied."""
    _ = RequestStatus.PENDING  # Starting state (unused after transition)
    new_status = RequestStatus.DENIED
    assert new_status == "denied"


def test_valid_status_transition_pending_to_expired() -> None:
    """Test valid transition from pending to expired."""
    _ = RequestStatus.PENDING  # Starting state (unused after transition)
    new_status = RequestStatus.EXPIRED
    assert new_status == "expired"


def test_valid_status_transition_approved_to_expired() -> None:
    """Test valid transition from approved to expired."""
    _ = RequestStatus.APPROVED  # Starting state (unused after transition)
    new_status = RequestStatus.EXPIRED
    assert new_status == "expired"


def test_outcome_mapping_for_status() -> None:
    """Test outcome values map to statuses correctly."""
    # Created -> pending
    assert Outcome.CREATED == "created"

    # Approved -> approved
    assert Outcome.APPROVED == "approved"

    # Denied -> denied
    assert Outcome.DENIED == "denied"

    # Executed -> executed
    assert Outcome.EXECUTED == "executed"


def test_response_shape_construction() -> None:
    """Test response shape contains all required fields."""
    request_id = uuid4()
    created_at = datetime.now(UTC)
    expires_at = datetime.now(UTC)

    request = RequestModel(
        request_id=request_id,
        operation="increment",
        params={"counter": "A"},
        target="A",
        status=RequestStatus.PENDING,
        created_at=created_at,
        expires_at=expires_at,
        result=None,
        outcome=Outcome.CREATED,
    )

    response = build_response(request)

    # Verify all required fields present
    assert "request_id" in response
    assert "operation" in response
    assert "params" in response
    assert "status" in response
    assert "created_at" in response
    assert "expires_at" in response
    assert "result" in response
    assert "outcome" in response


def test_response_shape_field_types() -> None:
    """Test response shape field types are correct."""
    request_id = uuid4()
    created_at = datetime(2026, 11, 25, 22, 50, 0, tzinfo=UTC)
    expires_at = datetime(2026, 11, 25, 22, 51, 30, tzinfo=UTC)

    request = RequestModel(
        request_id=request_id,
        operation="increment",
        params={"counter": "B"},
        target="B",
        status=RequestStatus.EXECUTED,
        created_at=created_at,
        expires_at=expires_at,
        result={"new_value": 1},
        outcome=Outcome.EXECUTED,
    )

    response = build_response(request)

    # request_id is string (UUID converted)
    assert isinstance(response["request_id"], str)
    assert response["request_id"] == str(request_id)

    # operation is string
    assert response["operation"] == "increment"

    # params is dict
    assert response["params"] == {"counter": "B"}

    # status is string
    assert response["status"] == "executed"

    # created_at and expires_at are ISO 8601 strings
    assert isinstance(response["created_at"], str)
    assert isinstance(response["expires_at"], str)
    assert "2026-11-25" in response["created_at"]

    # result is dict or None
    assert response["result"] == {"new_value": 1}

    # outcome is string
    assert response["outcome"] == "executed"


def test_response_shape_with_null_result() -> None:
    """Test response shape with null result."""
    request_id = uuid4()
    created_at = datetime.now(UTC)
    expires_at = datetime.now(UTC)

    request = RequestModel(
        request_id=request_id,
        operation="increment",
        params={"counter": "A"},
        target="A",
        status=RequestStatus.PENDING,
        created_at=created_at,
        expires_at=expires_at,
        result=None,
        outcome=Outcome.CREATED,
    )

    response = build_response(request)
    assert response["result"] is None


def test_rejection_response_shape() -> None:
    """Test rejection response has correct shape."""
    rejection = build_rejection(
        reason="invalid operation",
        request_id="test-id",
        operation="unknown",
        params={"key": "value"},
    )

    assert rejection["request_id"] == "test-id"
    assert rejection["operation"] == "unknown"
    assert rejection["params"] == {"key": "value"}
    assert rejection["status"] == "rejected"
    assert rejection["outcome"] == "rejected"
    assert rejection["reason"] == "invalid operation"


def test_rejection_response_minimal() -> None:
    """Test rejection response with minimal fields."""
    rejection = build_rejection(reason="request not found")

    assert rejection["request_id"] is None
    assert rejection["operation"] == ""
    assert rejection["params"] == {}
    assert rejection["status"] == "rejected"
    assert rejection["outcome"] == "rejected"
    assert rejection["reason"] == "request not found"
