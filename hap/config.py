"""
Configuration loading for HAP.

Loads database connection settings and TTL from environment variables
and secret files.
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class DatabaseConfig:
    """Database connection configuration."""

    host: str
    port: int
    name: str
    secret_dir: Path


@dataclass
class Config:
    """HAP configuration."""

    database: DatabaseConfig
    request_ttl_seconds: int


def load_config() -> Config:
    """
    Load configuration from environment variables.

    Required environment variables:
    - HAP_DB_HOST
    - HAP_DB_PORT
    - HAP_DB_NAME
    - HAP_SECRET_DIR (directory with one role-named file per login role)

    Optional:
    - HAP_REQUEST_TTL_SECONDS (default: 90, range: >0 and ≤86400)

    Returns:
        Config object

    Raises:
        ValueError: If required config is missing or invalid
    """
    # Database config
    host = os.getenv("HAP_DB_HOST")
    if not host:
        raise ValueError("HAP_DB_HOST environment variable is required")

    port_str = os.getenv("HAP_DB_PORT")
    if not port_str:
        raise ValueError("HAP_DB_PORT environment variable is required")

    try:
        port = int(port_str)
    except ValueError as e:
        raise ValueError(f"HAP_DB_PORT must be an integer, got: {port_str}") from e

    name = os.getenv("HAP_DB_NAME")
    if not name:
        raise ValueError("HAP_DB_NAME environment variable is required")

    secret_dir_str = os.getenv("HAP_SECRET_DIR")
    if not secret_dir_str:
        raise ValueError("HAP_SECRET_DIR environment variable is required")

    secret_dir = Path(secret_dir_str)
    if not secret_dir.exists():
        raise ValueError(f"HAP_SECRET_DIR does not exist: {secret_dir}")

    if not secret_dir.is_dir():
        raise ValueError(f"HAP_SECRET_DIR is not a directory: {secret_dir}")

    # TTL config
    ttl_str = os.getenv("HAP_REQUEST_TTL_SECONDS", "90")
    try:
        ttl = int(ttl_str)
    except ValueError as e:
        raise ValueError(f"HAP_REQUEST_TTL_SECONDS must be an integer, got: {ttl_str}") from e

    if ttl <= 0:
        raise ValueError(f"HAP_REQUEST_TTL_SECONDS must be greater than 0, got: {ttl}")

    if ttl > 86400:
        raise ValueError(f"HAP_REQUEST_TTL_SECONDS must be at most 86400, got: {ttl}")

    db_config = DatabaseConfig(host=host, port=port, name=name, secret_dir=secret_dir)

    return Config(database=db_config, request_ttl_seconds=ttl)


def load_password(secret_dir: Path, role: str) -> str:
    """
    Load the password of a database role from its secret file.

    The file is named exactly like the role, with no extension. One trailing newline
    is removed; nothing else is altered.

    Args:
        secret_dir: Path to secret directory
        role: Role name (e.g., "hap_executor")

    Returns:
        Password string

    Raises:
        ValueError: If the role is not a plain file name, or the file is missing,
            unreadable or empty. The message never contains file content.
    """
    if not role or role in (".", "..") or "/" in role or "\\" in role or "\x00" in role:
        raise ValueError("Invalid role name for secret file")

    password_file = secret_dir / role
    try:
        raw = password_file.read_bytes()
    except OSError as e:
        raise ValueError(f"Secret file for role '{role}' not found or unreadable") from e

    try:
        password = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"Secret file for role '{role}' is not valid UTF-8") from None

    if password.endswith("\r\n"):
        password = password[:-2]
    elif password.endswith("\n"):
        password = password[:-1]

    if not password:
        raise ValueError(f"Secret file for role '{role}' is empty")

    return password


def load_startup_config(role: str) -> Config:
    """
    Load configuration and check that the secret file of ``role`` is readable.

    Each process calls this with the role it connects as, so it fails at start with
    a clear message instead of at the first connection.

    Raises:
        ValueError: If a variable or the role's secret file is missing or invalid.
    """
    config = load_config()
    load_password(config.database.secret_dir, role)
    return config

def validate_config(config: Config) -> None:
    """
    Validate configuration is complete and correct.

    Args:
        config: Configuration to validate

    Raises:
        ValueError: If configuration is invalid
    """
    # Secret files are checked per process by load_startup_config; each process
    # needs only the file of the role it connects as.
    # Validate TTL range
    if config.request_ttl_seconds <= 0 or config.request_ttl_seconds > 86400:
        raise ValueError(
            f"request_ttl_seconds must be in range (0, 86400], "
            f"got: {config.request_ttl_seconds}"
        )

    logger.info(
        f"Configuration validated: "
        f"host={config.database.host}, "
        f"port={config.database.port}, "
        f"db={config.database.name}, "
        f"ttl={config.request_ttl_seconds}s"
    )
