"""Runs ``python -m hap.decide`` as a child process and parses its public reply."""

from collections.abc import Mapping

from hap.console.model import Decision

UNAVAILABLE = Decision(False, "unavailable")


def parse_decision_reply(returncode: int, stdout: str, stderr: str) -> Decision:
    return UNAVAILABLE


def child_env(decide_secret_dir: str, env: Mapping[str, str]) -> dict[str, str]:
    return {}


class SubprocessDecisionRunner:
    def __init__(self, decide_secret_dir: str, env: Mapping[str, str]) -> None:
        self._dir = decide_secret_dir
        self._env = dict(env)

    async def decide(self, action: str, request_id: str) -> Decision:
        return UNAVAILABLE
