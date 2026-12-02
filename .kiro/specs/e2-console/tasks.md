# Tasks: GF-01-E2-TUI, the human console

Commit order: spec, RED (tag `e2-tui-red`), implementation, task marks (tag `e2-tui-close`).

- [x] 1. Spec (requirements, design, tasks)
- [x] 2. RED: stubs of `hap/console/*` and `scripts/demo_agent.py` that fail the N1 tests for the stated reason
  - [x] 2.1 N1 console tests (ordering, DB clock, a/d + y, non-pending, cancel, reply display, no secrets, role refusal)
  - [x] 2.2 N1 demo agent tests, bootstrap viewer tests
  - [x] 2.3 N2 `tests/integration/test_console.py`; `hap_viewer` in `EXPECTED_PRIVILEGES`
- [x] 3. `textual` pinned in `pyproject.toml`
- [x] 4. GREEN: model, roles, runner, data, app, main
- [x] 5. GREEN: bootstrap creates `hap_viewer` when its secret exists
- [x] 6. GREEN: `scripts/demo_agent.py`
- [x] 7. Compose services `console` and `demo-agent`
- [x] 8. README: Quickstart (demo), role table, dependency table, secrets snippet
- [x] 9. ruff clean, mypy clean for the new files, 255 old tests pass, tag `e2-tui-close`, bundle `tb1-p2-close..e2-tui-close`

## Amendment P2: synthetic suite and the viewer role

Commit order: spec, RED (tag `e2-tui-p2-red`), change, task marks (tag `e2-tui-p2-close`).

- [x] 10. Generator writes `bootstrap/hap_viewer` and `console/hap_viewer` (R-19)
  - [x] 10.1 Unit test of the generator (RED first)
  - [x] 10.2 Generator change
  - [x] 10.3 Synthetic test reads a row as `hap_viewer` via `console/`


## Amendment P3: demo agent acts on approval, ghost panel

Commit order: spec, RED A (tag `e2-tui-p3-red`), change A, RED B, change B, task marks (tag `e2-tui-p3-close`).

- [x] 11. Block A: demo agent (R-20 to R-22)
  - [x] 11.1 RED: unit tests (execute in the same poll, never execute denied or expired, print once per change, interval 3, `--server-log`, stderr routing)
  - [x] 11.2 `scripts/demo_agent.py`; README Quickstart lines about the agent's options
- [x] 12. Block B: ghost panel (R-23), only after Block A is GREEN
  - [x] 12.1 RED: Pilot tests at 160x40 and 90x30
  - [x] 12.2 `hap/console/` ghost panel


## Amendment P4: the ghost in Braille and colour

Commit order: spec, RED (tag `e2-tui-p4-red`), change, then Block B (R-25) if Block A is GREEN, task marks (tag `e2-tui-p4-close`).

- [x] 13. Block A: Braille ghost with status colour (R-24)
  - [x] 13.1 RED: `tests/unit/test_console_ghost_art.py`
  - [x] 13.2 `hap/console/ghost.py` (`ART`, `COLOR`, `CAPTION`, `ghost_art`, `ghost_color`), ghost lines of `hap/console/app.py`, `visible` helper typing
- [x] 14. Block B: the ghost blinks (R-25), only after Block A is GREEN
  - [x] 14.1 RED: `tests/unit/test_console_ghost_blink.py`
  - [x] 14.2 `BLINK` and `ghost_blink_art` in `hap/console/ghost.py`; `blink`, `unblink` and the timer in `hap/console/app.py`

## Amendment P5: Kiro as the governed agent

Commit order: spec, RED (tag `e2-tui-p5-red`), change, task marks (tag `e2-tui-p5-close`).

- [ ] 15. Kiro custom agent (R-26, R-27)
  - [ ] 15.1 RED: `tests/unit/test_kiro_agent.py`
  - [ ] 15.2 `.kiro/agents/ghostface-agent.json` and the README section "Kiro as the governed agent"
