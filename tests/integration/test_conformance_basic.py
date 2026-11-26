"""
Integration tests for C-01 to C-03: Basic request lifecycle.
"""

import psycopg
import pytest

from hap.config import Config
from hap.db import get_connection, transaction
from hap.executor import create_request, execute_request


def test_c01_pending_request_no_effect(config: Config, executor_conn: psycopg.Connection) -> None:
    """
    C-01: Pending request, no effect.

    Given: A request is created
    When: No approval or denial is recorded
    Then: The governed resource is unchanged
    """
    # Get initial counter value
    with executor_conn.cursor() as cur:
        cur.execute("SELECT counter_value FROM hap.resource WHERE counter_name = 'A'")
        initial_value = cur.fetchone()[0]  # type: ignore

    # Create pending request
    with get_connection(config, "hap_executor") as conn:
        with transaction(conn):
            response = create_request(conn, config, "increment", {"counter": "A"})

    assert response["status"] == "pending"
    _ = response["request_id"]  # Request created but not used further in this test

    # Verify counter unchanged
    with executor_conn.cursor() as cur:
        cur.execute("SELECT counter_value FROM hap.resource WHERE counter_name = 'A'")
        final_value = cur.fetchone()[0]  # type: ignore

    assert final_value == initial_value, "Counter should not change for pending request"


def test_c02_denied_request_no_effect(config: Config, executor_conn: psycopg.Connection) -> None:
    """
    C-02: Denied request, no effect.

    Given: A request is denied
    When: execute_request is called
    Then: Execution is rejected and resource is unchanged
    """
    # Get initial value
    with executor_conn.cursor() as cur:
        cur.execute("SELECT counter_value FROM hap.resource WHERE counter_name = 'B'")
        initial_value = cur.fetchone()[0]  # type: ignore

    # Create request
    with get_connection(config, "hap_executor") as conn:
        with transaction(conn):
            response = create_request(conn, config, "increment", {"counter": "B"})
            request_id = response["request_id"]

    # Deny request
    with executor_conn.cursor() as cur:
        cur.execute(
            "SELECT request_id, operation, target FROM hap.requests WHERE request_id = %s",
            (request_id,),
        )
        row = cur.fetchone()
        assert row is not None

        cur.execute(
            """
            INSERT INTO hap.approvals (request_id, operation, target, approved)
            VALUES (%s, %s, %s, FALSE)
            """,
            (request_id, row[1], row[2]),
        )
        cur.execute(
            "UPDATE hap.requests SET status = 'denied', outcome = 'denied' WHERE request_id = %s",
            (request_id,),
        )
        executor_conn.commit()

    # Attempt execution
    from uuid import UUID

    from hap.errors import RejectedError

    with get_connection(config, "hap_executor") as conn:
        with transaction(conn, isolation_level="SERIALIZABLE"):
            with pytest.raises(RejectedError, match="denied"):
                execute_request(conn, UUID(request_id))

    # Verify counter unchanged
    with executor_conn.cursor() as cur:
        cur.execute("SELECT counter_value FROM hap.resource WHERE counter_name = 'B'")
        final_value = cur.fetchone()[0]  # type: ignore

    assert final_value == initial_value, "Counter should not change for denied request"


def test_c03_one_approval_one_effect(config: Config, executor_conn: psycopg.Connection) -> None:
    """
    C-03: One approval, exactly one effect.

    Given: A request is approved once
    When: execute_request is called
    Then: The effect is applied exactly once
    """
    # Get initial value
    with executor_conn.cursor() as cur:
        cur.execute("SELECT counter_value FROM hap.resource WHERE counter_name = 'A'")
        initial_value = cur.fetchone()[0]  # type: ignore

    # Create request
    with get_connection(config, "hap_executor") as conn:
        with transaction(conn):
            response = create_request(conn, config, "increment", {"counter": "A"})
            request_id = response["request_id"]

    # Approve request
    with executor_conn.cursor() as cur:
        cur.execute(
            "SELECT request_id, operation, target FROM hap.requests WHERE request_id = %s",
            (request_id,),
        )
        row = cur.fetchone()
        assert row is not None

        cur.execute(
            """
            INSERT INTO hap.approvals (request_id, operation, target, approved)
            VALUES (%s, %s, %s, TRUE)
            """,
            (request_id, row[1], row[2]),
        )
        cur.execute(
            "UPDATE hap.requests SET status = 'approved', outcome = 'approved' "
            "WHERE request_id = %s",
            (request_id,),
        )
        executor_conn.commit()

    # Execute
    from uuid import UUID

    with get_connection(config, "hap_executor") as conn:
        with transaction(conn, isolation_level="SERIALIZABLE"):
            result = execute_request(conn, UUID(request_id))

    assert result["status"] == "executed"
    assert result["result"]["new_value"] == initial_value + 1

    # Verify counter incremented exactly once
    with executor_conn.cursor() as cur:
        cur.execute("SELECT counter_value FROM hap.resource WHERE counter_name = 'A'")
        final_value = cur.fetchone()[0]  # type: ignore

    assert final_value == initial_value + 1, "Counter should increment exactly once"
