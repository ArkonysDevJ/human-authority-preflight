"""
Unit tests for error sanitization (GF-INV-10).
"""

import psycopg

import pytest

from hap.errors import (
    DatabaseError,
    IndeterminateError,
    NotFoundError,
    RejectedError,
    ValidationError,
    generic_rejection,
    sanitize_error,
)


def test_sanitize_validation_error() -> None:
    """Test validation error sanitized to generic message."""
    exc = ValidationError("Schema constraint check_counter_valid failed")
    result = sanitize_error(exc, "request_operation")
    assert result == "invalid parameters"
    assert "check_counter_valid" not in result
    assert "schema" not in result.lower()


def test_sanitize_not_found_error() -> None:
    """Test not found error sanitized."""
    exc = NotFoundError("SELECT failed on table hap.requests")
    result = sanitize_error(exc, "get_request")
    assert result == "request not found"
    assert "SELECT" not in result
    assert "hap.requests" not in result


def test_sanitize_rejected_error() -> None:
    """Test rejected error passes through (already sanitized)."""
    exc = RejectedError("not approved")
    result = sanitize_error(exc, "execute_request")
    assert result == "not approved"


def test_sanitize_indeterminate_error() -> None:
    """Test indeterminate error sanitized."""
    exc = IndeterminateError("Connection lost during COMMIT")
    result = sanitize_error(exc, "execute_request")
    assert result == "indeterminate"
    assert "COMMIT" not in result
    assert "Connection" not in result


def test_sanitize_database_error() -> None:
    """Test database error sanitized to generic message."""
    exc = DatabaseError("Connection to localhost:5432 failed")
    result = sanitize_error(exc, "bootstrap")
    assert result == "operation failed"
    assert "localhost" not in result
    assert "5432" not in result


def test_sanitize_generic_exception() -> None:
    """Test generic exception sanitized."""
    exc = Exception("Internal error: /var/secrets/hap_executor.txt not found")
    result = sanitize_error(exc, "config_load")
    assert result == "operation failed"
    assert "/var/secrets" not in result
    assert "hap_executor" not in result


def test_sanitize_sql_error() -> None:
    """Test SQL error details not exposed."""
    # Simulate a psycopg error (use generic Exception as placeholder)
    exc = Exception(
        'INSERT INTO hap.requests failed: duplicate key value violates '
        'unique constraint "requests_pkey"'
    )
    result = sanitize_error(exc, "request_operation")
    assert result == "operation failed"
    assert "INSERT" not in result
    assert "requests_pkey" not in result
    assert "constraint" not in result


def test_sanitize_path_not_in_error() -> None:
    """Test file paths not exposed in errors."""
    exc = Exception("Could not read /home/user/.secrets/password.txt")
    result = sanitize_error(exc, "load_password")
    assert result == "operation failed"
    assert "/home/user" not in result
    assert ".secrets" not in result


def test_sanitize_connection_string_not_exposed() -> None:
    """Test connection strings not exposed in errors."""
    exc = Exception(
        "Connection failed: postgresql://hap_agent:secret123@localhost:5432/hap"
    )
    result = sanitize_error(exc, "db_connect")
    assert result == "operation failed"
    assert "secret123" not in result
    assert "postgresql://" not in result


def test_generic_rejection_valid_reasons() -> None:
    """Test generic rejection with valid reason codes."""
    assert generic_rejection("invalid operation") == "invalid operation"
    assert generic_rejection("invalid parameters") == "invalid parameters"
    assert generic_rejection("request not found") == "request not found"
    assert generic_rejection("not approved") == "not approved"
    assert generic_rejection("expired") == "expired"
    assert generic_rejection("denied") == "denied"


def test_generic_rejection_invalid_reason() -> None:
    """Test generic rejection with invalid reason code."""
    result = generic_rejection("internal database error")
    assert result == "operation failed"


def test_error_no_stack_trace_exposed() -> None:
    """Test stack trace not in sanitized error."""
    try:
        raise ValueError("Internal validation failed at line 123")
    except ValueError as exc:
        result = sanitize_error(exc, "validate")
        assert "line 123" not in result
        assert "Traceback" not in result
        assert "ValueError" not in result
