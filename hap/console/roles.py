"""Which database role the console may read with."""

READ_ROLES = ("hap_viewer", "hap_agent")


class ConsoleConfigError(Exception):
    """The console is configured in a way it refuses. The message is fixed text."""


def validate_read_role(role: str, bootstrap_user: str) -> None:
    """Raise ``ConsoleConfigError`` unless ``role`` is an allowed read-only role.

    ``hap_viewer`` is option V. ``hap_agent`` is option A, which is documented but not used.
    ``hap_executor``, ``hap_decider``, the bootstrap user and any other name are refused.
    """
    if role in READ_ROLES and role != bootstrap_user:
        return
    raise ConsoleConfigError(
        "the console reads with one read-only role (hap_viewer); the configured role is refused"
    )
