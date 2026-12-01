"""N1: the synthetic secrets generator also covers hap_viewer. No database."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "make_synthetic_secrets.py"


def load_generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_synthetic_secrets", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_viewer_password_is_written_to_bootstrap_and_console(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    generator = load_generator()
    monkeypatch.setattr(sys, "argv", ["make_synthetic_secrets.py", str(tmp_path)])
    assert generator.main() == 0

    bootstrap_file = tmp_path / "bootstrap" / "hap_viewer"
    console_file = tmp_path / "console" / "hap_viewer"
    assert bootstrap_file.is_file()
    assert console_file.is_file()
    content = bootstrap_file.read_bytes()
    assert content == console_file.read_bytes()
    text = content.decode("utf-8")
    missing = [char for char in generator.RESERVED if char not in text]
    assert missing == []
