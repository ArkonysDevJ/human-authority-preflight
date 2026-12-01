"""Runs ``python -m hap.decide`` as a child process and parses its public reply.

The console never writes to the database and never connects as ``hap_decider``: the only
path to a decision is the child process, which uses the decision service's own secret
directory. Only reasons of the public closed list are ever shown.
"""

import asyncio
import json
import logging
import sys
from collections.abc import Mapping
from typing import Any

from hap.console.model import Decision
from hap.models import REASONS

logger = logging.getLogger(__name__)

UNAVAILABLE = Decision(False, "unavailable")
CHILD_TIMEOUT_SECONDS = 30.0
PUBLIC_FIELDS = frozenset(
    {
        "request_id",
        "operation",
        "params",
        "status",
        "created_at",
        "expires_at",
        "result",
        "outcome",
        "reason",
    }
)
_INHERITED = ("PATH", "SYSTEMROOT", "HAP_DB_HOST", "HAP_DB_PORT", "HAP_DB_NAME")


def _public_reply(text: str) -> dict[str, Any] | None:
    """Parse one JSON object that has exactly the nine public fields, or None."""
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    if not isinstance(parsed, dict) or set(parsed) != PUBLIC_FIELDS:
        return None
    return parsed


def parse_decision_reply(returncode: int, stdout: str, stderr: str) -> Decision:
    """Exit 0 with a reply on stdout, or exit 1 with one on stderr; anything else: unavailable."""
    if returncode == 0:
        reply = _public_reply(stdout)
        if reply and reply["reason"] is None and reply["outcome"] in ("approved", "denied"):
            return Decision(True, str(reply["outcome"]))
    elif returncode == 1:
        reply = _public_reply(stderr)
        if reply and isinstance(reply["reason"], str) and reply["reason"] in REASONS:
            return Decision(False, reply["reason"])
    return UNAVAILABLE


def child_env(decide_secret_dir: str, env: Mapping[str, str]) -> dict[str, str]:
    """The child's whole environment: the decision service's settings and nothing else."""
    out = {name: env[name] for name in _INHERITED if name in env}
    out["HAP_SECRET_DIR"] = decide_secret_dir
    return out


class SubprocessDecisionRunner:
    """Decides by running ``python -m hap.decide approve|deny <id>``."""

    def __init__(self, decide_secret_dir: str, env: Mapping[str, str]) -> None:
        self._dir = decide_secret_dir
        self._env = dict(env)

    async def decide(self, action: str, request_id: str) -> Decision:
        if action not in ("approve", "deny"):
            return UNAVAILABLE
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "hap.decide",
                action,
                request_id,
                env=child_env(self._dir, self._env),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as e:
            logger.error("Decision child did not start (%s)", type(e).__name__)
            return UNAVAILABLE
        try:
            out, err = await asyncio.wait_for(proc.communicate(), CHILD_TIMEOUT_SECONDS)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            logger.error("Decision child timed out")
            return UNAVAILABLE
        return parse_decision_reply(
            proc.returncode if proc.returncode is not None else -1,
            out.decode("utf-8", "replace"),
            err.decode("utf-8", "replace"),
        )
