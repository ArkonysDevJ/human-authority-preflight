"""
Bootstrap HAP database schema and roles.
"""

import logging
import os
import sys

import psycopg
from psycopg import sql

from hap.bootstrap.schema import BOOTSTRAP_STATEMENTS, CREATE_ROLES
from hap.config import load_config

logger = logging.getLogger(__name__)


def bootstrap() -> int:
    """
    Bootstrap HAP database schema, roles and permissions.

    Returns:
        Exit code (0 for success, non-zero for failure)
    """
    try:
        config = load_config()
    except ValueError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 1

    # Get role passwords from environment or files
    try:
        executor_password = os.getenv("HAP_EXECUTOR_PASSWORD")
        agent_password = os.getenv("HAP_AGENT_PASSWORD")
        observer_password = os.getenv("HAP_OBSERVER_PASSWORD")

        if not executor_password:
            password_file = config.database.secret_dir / "hap_executor.txt"
            if password_file.exists():
                executor_password = password_file.read_text().strip()

        if not agent_password:
            password_file = config.database.secret_dir / "hap_agent.txt"
            if password_file.exists():
                agent_password = password_file.read_text().strip()

        if not observer_password:
            password_file = config.database.secret_dir / "hap_observer.txt"
            if password_file.exists():
                observer_password = password_file.read_text().strip()

        if not all([executor_password, agent_password, observer_password]):
            raise ValueError("Missing role passwords in environment or secret files")

    except Exception as e:
        print(f"Failed to load passwords: {e}", file=sys.stderr)
        return 1

    # Connect as postgres user (superuser) to create roles and schema
    admin_password = os.getenv("HAP_ADMIN_PASSWORD")
    if not admin_password:
        admin_file = config.database.secret_dir / "postgres.txt"
        if admin_file.exists():
            admin_password = admin_file.read_text().strip()
        else:
            admin_file = config.database.secret_dir / "admin.txt"
            if admin_file.exists():
                admin_password = admin_file.read_text().strip()

    if not admin_password:
        print(
            "HAP_ADMIN_PASSWORD environment variable or postgres.txt/admin.txt "
            "file required for bootstrap",
            file=sys.stderr,
        )
        return 1

    conn_str = (
        f"postgresql://postgres:{admin_password}@"
        f"{config.database.host}:{config.database.port}/{config.database.name}"
    )

    try:
        conn = psycopg.connect(conn_str, autocommit=True)
    except psycopg.Error as e:
        print(f"Failed to connect to database: {e}", file=sys.stderr)
        return 1

    try:
        with conn.cursor() as cur:
            # Create roles first
            logger.info("Creating roles...")
            cur.execute(
                CREATE_ROLES,
                {
                    "executor_password": executor_password,
                    "agent_password": agent_password,
                    "observer_password": observer_password,
                },
            )

            # Execute bootstrap statements
            for name, statement in BOOTSTRAP_STATEMENTS:
                logger.info(f"Executing {name}...")
                cur.execute(statement)

        print("Bootstrap completed successfully")
        return 0

    except psycopg.Error as e:
        print(f"Bootstrap failed: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def all_schema_statements() -> list[sql.Composed | sql.SQL]:
    """Return every schema statement of ``BOOTSTRAP_STATEMENTS`` composed with ``psycopg.sql``."""
    raise NotImplementedError("all_schema_statements")
