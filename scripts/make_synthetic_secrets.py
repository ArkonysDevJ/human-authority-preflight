"""Generate synthetic role passwords with reserved characters. Output must never be committed.

Usage: python scripts/make_synthetic_secrets.py <output-dir>
"""

import secrets
import sys
from pathlib import Path

ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
RESERVED = "@:/?#%'\"\\ "
ROLES = ("hap_executor", "hap_agent", "hap_observer", "hap_decider")
VIEWER = "hap_viewer"
DIRECTORIES = {
    "db": ("postgres",),
    "bootstrap": ("postgres", *ROLES, VIEWER),
    "mcp": ("hap_executor",),
    "observe": ("hap_observer",),
    "console": (VIEWER,),
}


def make_password() -> str:
    """Return a password that contains every reserved character at least once."""
    chars = [secrets.choice(ALPHABET) for _ in range(12)] + list(RESERVED)
    secrets.SystemRandom().shuffle(chars)
    # Avoid leading/trailing space and newline: files must round-trip without edits.
    return "x" + "".join(chars) + "x"


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: make_synthetic_secrets.py <output-dir>", file=sys.stderr)
        return 2
    out = Path(sys.argv[1])
    passwords = {name: make_password() for name in ("postgres", *ROLES, VIEWER)}
    for directory, names in DIRECTORIES.items():
        target = out / directory
        target.mkdir(parents=True, exist_ok=True)
        for name in names:
            (target / name).write_bytes(passwords[name].encode("utf-8"))
    print(f"Synthetic secrets written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
