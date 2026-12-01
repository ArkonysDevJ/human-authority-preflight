"""Environment, role check and wiring of the console.

Configuration (environment, as for the other HAP processes):

- ``HAP_DB_HOST``, ``HAP_DB_PORT``, ``HAP_DB_NAME``: the database.
- ``HAP_SECRET_DIR``: the console's own secret directory, holding only the read role's file.
- ``HAP_DECIDE_SECRET_DIR``: the decision service's secret directory, used only by the child
  process ``python -m hap.decide``.
- ``HAP_CONSOLE_ROLE`` (default ``hap_viewer``) and ``HAP_BOOTSTRAP_USER`` (default
  ``postgres``): the console refuses to start with a role that can write, or the bootstrap user.

A failure prints one fixed line. It never prints a path, a variable's value or a driver message.
"""

import logging
import os
import sys
from pathlib import Path

from hap.config import load_startup_config
from hap.console.app import ConsoleApp
from hap.console.data import PgConsoleData
from hap.console.roles import ConsoleConfigError, validate_read_role
from hap.console.runner import SubprocessDecisionRunner

DEFAULT_ROLE = "hap_viewer"
DEFAULT_BOOTSTRAP_USER = "postgres"
CONFIG_ERROR = (
    "console: configuration error; check HAP_DB_HOST, HAP_DB_PORT, HAP_DB_NAME, "
    "HAP_SECRET_DIR, HAP_DECIDE_SECRET_DIR and the secret file of the read role"
)


def build() -> ConsoleApp:
    """Validate the role first, then load the configuration and wire the app."""
    role = os.environ.get("HAP_CONSOLE_ROLE") or DEFAULT_ROLE
    bootstrap_user = os.environ.get("HAP_BOOTSTRAP_USER") or DEFAULT_BOOTSTRAP_USER
    validate_read_role(role, bootstrap_user)
    decide_dir = os.environ.get("HAP_DECIDE_SECRET_DIR")
    if not decide_dir or not Path(decide_dir).is_dir():
        raise ConsoleConfigError("HAP_DECIDE_SECRET_DIR must name the decision service's directory")
    config = load_startup_config(role)
    data = PgConsoleData(config, role, bootstrap_user=bootstrap_user)
    runner = SubprocessDecisionRunner(decide_dir, os.environ)
    return ConsoleApp(data, runner)


def main() -> int:
    # The terminal belongs to the UI: log records are dropped, not printed over it.
    logging.getLogger("hap").addHandler(logging.NullHandler())
    try:
        app = build()
    except ConsoleConfigError as e:
        print(f"console: {e}", file=sys.stderr)
        return 1
    except ValueError:
        print(CONFIG_ERROR, file=sys.stderr)
        return 1
    app.run()
    return 0
