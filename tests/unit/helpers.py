"""Shared helpers for E1-P1 unit tests."""

from pathlib import Path

# Contains every reserved character the work order lists, plus a space.
NASTY = "p@ss:w/o?r#d%'\"\\ end"


def write_secrets(directory: Path, files: dict[str, str]) -> Path:
    """Create ``directory`` with one role-named file per entry (no trailing newline added)."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (directory / name).write_bytes(content.encode("utf-8"))
    return directory


def base_env(secret_dir: Path) -> dict[str, str]:
    """Return a complete valid environment for the HAP processes."""
    return {
        "HAP_DB_HOST": "dbhost",
        "HAP_DB_PORT": "5433",
        "HAP_DB_NAME": "hapdb",
        "HAP_SECRET_DIR": str(secret_dir),
    }
