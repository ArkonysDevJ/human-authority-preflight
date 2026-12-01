"""N1: scripts/demo_agent.py, argument handling and reply parsing, with a fake MCP session."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from hap.models import build_reply

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_agent.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_agent", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Content:
    def __init__(self, text: str) -> None:
        self.text = text


class Result:
    def __init__(self, payload: dict[str, Any] | str) -> None:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        self.content = [Content(text)]


def reply(
    request_id: str, status: str, outcome: str, params: dict[str, Any] | None = None
) -> dict[str, Any]:
    return build_reply(
        outcome,
        request_id=request_id,
        operation="increment",
        params=params or {"counter": "A"},
        status=status,
        created_at="2030-01-01T12:00:00+00:00",
        expires_at="2030-01-01T12:01:30+00:00",
    )


class FakeSession:
    """Three requests: r1 approved after two polls, r2 denied at once, r3 never decided."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.created = 0
        self.polls: dict[str, int] = {}

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Result:
        self.calls.append((name, arguments))
        if name == "request_operation":
            self.created += 1
            return Result(reply(f"r{self.created}", "pending", "created", arguments["params"]))
        request_id = arguments["request_id"]
        if name == "get_request":
            n = self.polls[request_id] = self.polls.get(request_id, 0) + 1
            if request_id == "r1":
                return Result(reply("r1", "approved" if n >= 2 else "pending", "read"))
            if request_id == "r2":
                return Result(reply("r2", "denied", "read"))
            return Result(reply("r3", "pending", "read", {"counter": "B"}))
        if name == "execute_request":
            return Result(reply(request_id, "executed", "executed"))
        raise AssertionError(f"unexpected tool {name}")


async def no_sleep(_seconds: float) -> None:
    return None


def test_arguments_have_defaults_and_are_validated() -> None:
    demo = load()
    args = demo.parse_args([])
    assert args.timeout == 120.0
    assert args.interval == 1.0
    args = demo.parse_args(["--timeout", "10", "--interval", "0.5"])
    assert (args.timeout, args.interval) == (10.0, 0.5)
    for bad in (
        ["--timeout", "0"],
        ["--interval", "-1"],
        ["--timeout", "abc"],
        ["--unknown"],
        ["extra"],
    ):
        with pytest.raises(SystemExit) as exc:
            demo.parse_args(bad)
        assert exc.value.code == 2


def test_parse_reply_accepts_only_the_public_nine_field_shape() -> None:
    demo = load()
    good = reply("r1", "pending", "created")
    assert demo.parse_reply(Result(good)) == good
    for bad in (
        "not json",
        json.dumps([1]),
        json.dumps({"request_id": "x"}),
        json.dumps({**good, "extra": 1}),
    ):
        with pytest.raises(ValueError):
            demo.parse_reply(Result(bad))
    with pytest.raises(ValueError):
        demo.parse_reply(object())


async def test_demo_creates_three_executes_only_the_approved_and_prints_each_reply() -> None:
    demo = load()
    session = FakeSession()
    lines: list[str] = []
    replies = await demo.run_demo(session, polls=3, interval=0.0, sleep=no_sleep, out=lines.append)

    created = [a["params"]["counter"] for n, a in session.calls if n == "request_operation"]
    assert created == ["A", "A", "B"]
    assert {n for n, _ in session.calls} <= {"request_operation", "get_request", "execute_request"}
    assert [a["request_id"] for n, a in session.calls if n == "execute_request"] == ["r1"]
    assert [r["request_id"] for r in replies] == ["r1", "r2", "r3"]
    assert [r["status"] for r in replies] == ["executed", "denied", "pending"]
    text = "\n".join(lines)
    for request_id in ("r1", "r2", "r3"):
        assert request_id in text
    assert "executed" in text and "denied" in text
    assert session.polls["r3"] == 3  # the wait is bounded by the number of polls


async def test_demo_stops_on_a_malformed_reply_quietly() -> None:
    demo = load()

    class Broken:
        async def call_tool(self, name: str, arguments: dict[str, Any]) -> Result:
            return Result("Traceback /srv/secret")

    lines: list[str] = []
    with pytest.raises(ValueError):
        await demo.run_demo(Broken(), polls=1, interval=0.0, sleep=no_sleep, out=lines.append)
    assert "Traceback" not in "\n".join(lines)
