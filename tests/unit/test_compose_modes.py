"""Approximate how Docker Compose resolves required variables, per documented mode.

Compose interpolates every string of every file it loads, in all services, before it
applies profiles. A required form (``${NAME:?msg}``, ``${NAME?msg}``) therefore fails for
the whole file when ``NAME`` is unset, even inside a profiled service. This test walks all
strings of the files that each README mode loads. It approximates Compose; the real check
is ``docker compose config -q`` in the Núcleo's environment.
"""

import re
import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"

# Variables each mode sets, according to its README commands.
MODES = {
    "main suite": {"HAP_SECRETS_BASE"},
    "synthetic-password suite": {"HAP_SYNTH_BASE"},
}

REQUIRED = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*):?\?[^}]*\}")


def readme_section(heading_fragment: str) -> str:
    """Return the text of the README ``###`` section whose heading contains the fragment."""
    parts = re.split(r"^### ", README.read_text(encoding="utf-8"), flags=re.MULTILINE)
    for part in parts[1:]:
        if heading_fragment in part.splitlines()[0]:
            return part
    raise AssertionError(f"README has no section about the {heading_fragment}")


def compose_files(section: str) -> list[str]:
    """Return the Compose files named by the ``docker compose`` commands of a section."""
    files: list[str] = []
    found = False
    for block in re.findall(r"```(?:bash|sh)?\n(.*?)```", section, flags=re.DOTALL):
        for line in block.splitlines():
            if not line.strip().startswith("docker compose"):
                continue
            found = True
            tokens = shlex.split(line)
            named = [
                tokens[i + 1]
                for i, token in enumerate(tokens[:-1])
                if token in ("-f", "--file")
            ]
            files.extend(named or ["compose.yaml"])
    assert found, "section has no docker compose command"
    return sorted(set(files))


def strings(node: Any) -> list[str]:
    """Return every string value and key found anywhere in a parsed YAML document."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in strings(k) + strings(v)]
    if isinstance(node, list):
        return [s for item in node for s in strings(item)]
    return []


@pytest.mark.parametrize("mode", list(MODES))
def test_required_variables_are_set_by_the_mode(mode: str) -> None:
    section = readme_section(mode)
    provided = MODES[mode]
    problems: list[str] = []
    for name in compose_files(section):
        document = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
        for text in strings(document):
            for match in REQUIRED.finditer(text.replace("$$", "")):
                if match.group(1) not in provided:
                    problems.append(f"{name}: {match.group(0)} needs {match.group(1)}")
    assert not problems, f"mode '{mode}' sets {sorted(provided)} but: {problems}"


def test_synthetic_section_sets_its_variable() -> None:
    assert "export HAP_SYNTH_BASE=" in readme_section("synthetic-password suite")
