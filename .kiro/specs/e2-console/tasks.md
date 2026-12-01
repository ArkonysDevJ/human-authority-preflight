# Tasks: GF-01-E2-TUI, the human console

Commit order: spec, RED (tag `e2-tui-red`), implementation, task marks (tag `e2-tui-close`).

- [ ] 1. Spec (requirements, design, tasks)
- [ ] 2. RED: stubs of `hap/console/*` and `scripts/demo_agent.py` that fail the N1 tests for the stated reason
  - [ ] 2.1 N1 console tests (ordering, DB clock, a/d + y, non-pending, cancel, reply display, no secrets, role refusal)
  - [ ] 2.2 N1 demo agent tests, bootstrap viewer tests
  - [ ] 2.3 N2 `tests/integration/test_console.py`; `hap_viewer` in `EXPECTED_PRIVILEGES`
- [ ] 3. `textual` pinned in `pyproject.toml`
- [ ] 4. GREEN: model, roles, runner, data, app, main
- [ ] 5. GREEN: bootstrap creates `hap_viewer` when its secret exists
- [ ] 6. GREEN: `scripts/demo_agent.py`
- [ ] 7. Compose services `console` and `demo-agent`
- [ ] 8. README: Quickstart (demo), role table, dependency table, secrets snippet
- [ ] 9. ruff clean, mypy clean for the new files, 255 old tests pass, tag `e2-tui-close`, bundle `tb1-p2-close..e2-tui-close`
