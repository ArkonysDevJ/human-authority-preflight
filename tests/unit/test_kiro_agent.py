"""N1: the Kiro custom agent file. No Docker, no Kiro: the file is only read and parsed."""

import json
import re
from pathlib import Path
from typing import Any

AGENT = Path(__file__).resolve().parents[2] / ".kiro" / "agents" / "ghostface-agent.json"
START = [
    "compose",
    "run",
    "--rm",
    "-T",
    "--no-deps",
    "demo-agent",
    "python",
    "-m",
    "hap.mcp_server",
]


def load() -> dict[str, Any]:
    assert AGENT.is_file(), str(AGENT)
    data = json.loads(AGENT.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_the_agent_has_a_name_and_only_the_hap_tools() -> None:
    data = load()
    assert data["name"] == "ghostface-agent"
    assert data["description"]
    assert data["tools"] == ["@hap"]
    assert "allowedTools" not in data


def test_no_permission_refers_to_anything_but_hap() -> None:
    data = load()
    permissions = data.get("permissions")
    if permissions is None:
        return
    for rule in permissions.get("rules", []):
        assert rule["capability"] == "mcp", rule
        assert rule["match"] and all(m.startswith("hap") for m in rule["match"]), rule


def test_the_only_mcp_server_starts_the_demo_agent_service_without_dependencies() -> None:
    data = load()
    assert list(data["mcpServers"]) == ["hap"]
    server = data["mcpServers"]["hap"]
    assert server["command"] == "docker"
    assert server["args"] == START
    assert "env" not in server


def test_the_file_has_no_secret_path_or_decision_surface() -> None:
    assert AGENT.is_file(), str(AGENT)
    text = AGENT.read_text(encoding="utf-8")
    lowered = text.lower()
    for forbidden in ("hap_secret", "password", "secret", "decide/", "hap.decide"):
        assert forbidden not in lowered, forbidden
    assert not re.search(r"[A-Za-z]:[\\/]", text), "absolute Windows path"
    assert not re.search(r"(^|[\"'\s=(])/[A-Za-z~.]", text), "absolute POSIX path"
    assert "~" not in text
