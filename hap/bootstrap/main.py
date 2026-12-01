"""
Bootstrap HAP database schema and roles.
"""

import logging
import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql

from hap.bootstrap.schema import (
    BOOTSTRAP_STATEMENTS,
    LOGIN_ROLES,
    VIEWER_GRANTS,
    VIEWER_ROLE,
    owner_role_statement,
    role_password_guc,
    role_setup_statement,
)
from hap.config import load_config, load_password

logger = logging.getLogger(__name__)

DEFAULT_BOOTSTRAP_USER = "postgres"


def all_schema_statements() -> list[sql.SQL]:
    """Return every schema statement of ``BOOTSTRAP_STATEMENTS`` composed with ``psycopg.sql``."""
    return [sql.SQL(statement) for _, statement in BOOTSTRAP_STATEMENTS]


def _read_passwords(secret_dir: Path, admin_user: str) -> dict[str, str]:
    """Read the admin password and the three role passwords, each from its own file."""
    return {name: load_password(secret_dir, name) for name in (admin_user, *LOGIN_ROLES)}


def _read_viewer_password(secret_dir: Path) -> str | None:
    """Option V: the password of ``hap_viewer``, or None when its secret file does not exist."""
    if not (secret_dir / VIEWER_ROLE).exists():
        return None
    return load_password(secret_dir, VIEWER_ROLE)


def bootstrap() -> int:
    """
    Bootstrap HAP database schema, roles and permissions in one transaction.

    Every step is transactional in PostgreSQL, so a failure leaves nothing behind.
    Passwords are set only for roles created by this run.

    Returns:
        Exit code (0 for success, non-zero for failure)
    """
    try:
        config = load_config()
        admin_user = os.environ.get("HAP_BOOTSTRAP_USER") or DEFAULT_BOOTSTRAP_USER
        passwords = _read_passwords(config.database.secret_dir, admin_user)
        viewer_password = _read_viewer_password(config.database.secret_dir)
    except ValueError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 1

    try:
        conn = psycopg.connect(
            host=config.database.host,
            port=config.database.port,
            dbname=config.database.name,
            user=admin_user,
            password=passwords[admin_user],
            autocommit=False,
        )
    except psycopg.Error as e:
        print(f"Failed to connect to database ({type(e).__name__})", file=sys.stderr)
        return 1

    try:
        with conn.cursor() as cur:
            logger.info("Creating roles...")
            for role in LOGIN_ROLES:
                cur.execute(
                    "SELECT set_config(%s, %s, true)", (role_password_guc(role), passwords[role])
                )
            cur.execute(owner_role_statement())
            for role in LOGIN_ROLES:
                cur.execute(role_setup_statement(role))
            if viewer_password is not None:
                cur.execute(
                    "SELECT set_config(%s, %s, true)",
                    (role_password_guc(VIEWER_ROLE), viewer_password),
                )
                cur.execute(role_setup_statement(VIEWER_ROLE))

            names = [name for name, _ in BOOTSTRAP_STATEMENTS]
            for name, statement in zip(names, all_schema_statements(), strict=True):
                logger.info("Executing %s...", name)
                cur.execute(statement)
            if viewer_password is not None:
                for grant in VIEWER_GRANTS:
                    cur.execute(sql.SQL(grant))

        conn.commit()
        if viewer_password is None:
            print(f"{VIEWER_ROLE}: no secret file; role not created (the console cannot connect)")
        print("Bootstrap completed successfully")
        return 0

    except psycopg.Error as e:
        conn.rollback()
        print(f"Bootstrap failed ({type(e).__name__}, SQLSTATE {e.sqlstate})", file=sys.stderr)
        return 1
    finally:
        conn.close()
