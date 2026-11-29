"""
Observer CLI for monitoring HAP resource state.
"""

import json
import sys
import time
from datetime import UTC, datetime

from hap.config import load_startup_config
from hap.db import execute_query, get_connection


def observe() -> int:
    """
    Observe resource state.

    Returns:
        Exit code (0 for success, non-zero for failure)
    """
    # Check for --watch flag
    watch_mode = "--watch" in sys.argv

    try:
        config = load_startup_config("hap_observer")
    except ValueError as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 1

    if watch_mode:
        # Watch mode: repeat every second
        try:
            while True:
                read_and_print(config)
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
    else:
        # Single read
        return read_and_print(config)


def read_and_print(config: object) -> int:
    """
    Read counters and print as JSON.

    Args:
        config: HAP configuration

    Returns:
        Exit code (0 for success, non-zero for failure)
    """
    try:
        with get_connection(config, "hap_observer") as conn:  # type: ignore
            rows = execute_query(
                conn, "SELECT counter_name, counter_value FROM hap.resource ORDER BY counter_name"
            )

            counters = {row["counter_name"]: row["counter_value"] for row in rows}

            output = {
                "counters": counters,
                "timestamp": datetime.now(UTC).isoformat(),
            }

            print(json.dumps(output))
            return 0

    except Exception:
        print(json.dumps({"error": "observation failed"}), file=sys.stderr)
        return 1
