"""Which database role the console may read with."""

READ_ROLES = ("hap_viewer", "hap_agent")


class ConsoleConfigError(Exception):
    """The console is configured in a way it refuses. The message is fixed text."""


def validate_read_role(role: str, bootstrap_user: str) -> None:
    """Raise ``ConsoleConfigError`` unless ``role`` is an allowed read-only role."""
