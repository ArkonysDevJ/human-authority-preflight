"""Environment, role check and wiring of the console."""

import sys
from collections.abc import Mapping


def main(env: Mapping[str, str] | None = None) -> int:
    print("console: not implemented", file=sys.stderr)
    return 1
