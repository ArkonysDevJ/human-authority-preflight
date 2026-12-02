# Requirements: GF-01-E2-TUI, the human console

Source: work order GF-01-E2-TUI v1 (01/12/2026). Authority: DN-74. Governs together with 33, 48, 53, 54 and the steering. Read-access option **V** (new login role `hap_viewer`). Starting point: `main` at `tb1-p2-close` (`0bd25f4`), by the Núcleo's instruction; `bridge/` is not touched.

## Purpose

A terminal UI for the person who holds authority: see what agents ask for, decide with one key. It replaces E2 "Sepulturero" (DN-74). It adds no new way to decide: the only path is still `hap.decide_request` through `hap_decider`.

## Requirements

### Console (`python -m hap.console`, Textual, pinned exactly)

- R-1. Header: "Ghostface · Human Authority Preflight", the database clock and counters A and B.
- R-2. Request table: short id, operation, params, target, status, time left until `expires_at` on the database clock, last outcome. Pending first, then the rest by `created_at` descending. At most 50 rows.
- R-3. Detail pane for the selected request: full id, params, result and its invocation history in order.
- R-4. Status bar: the result of the last decision using the `reason` of the public reply shape (the outcome when there is no reason). Never raw errors, paths or environment values.
- R-5. Keys: up and down select; `a` approve; `d` deny; `r` refresh; `q` quit. Approve and deny ask for one confirmation keystroke (`y`); any other key cancels. They act only on a pending request; on any other status nothing happens and the status bar says so.
- R-6. The view refreshes every second. Time is always computed from the database clock (`clock_timestamp()`), never the host clock.
- R-7. `textual` is pinned in `pyproject.toml`; the README dependency table records its licence (MIT).

### Decisions

- R-8. The console never writes to the database and never connects as `hap_decider`. It runs `python -m hap.decide approve|deny <id>` as a child process with the decision service's environment (`HAP_SECRET_DIR` is the value of `HAP_DECIDE_SECRET_DIR`). It parses the public reply from stdout (exit 0) or stderr (exit 1) and shows the `reason`. A malformed or failed child shows `unavailable` and no internal text.

### Read access (option V)

- R-9. New login role `hap_viewer`: `SELECT` on `hap.requests`, `hap.resource` and `hap.invocation_history`, `USAGE` on schema `hap`, nothing else (no write, no function, no `hap.approvals`). `PUBLIC` still has nothing (DN-41).
- R-10. Bootstrap creates it idempotently, in the same transaction and with the same convention as the other roles (secret file `hap_viewer`). Compatibility: the four-role bootstrap contract of E1 is unchanged, so the secret file of `hap_viewer` is optional for bootstrap. When it is present the role and its grants are created; when it is absent bootstrap prints one line saying the viewer role was not created. The console cannot start without the role.
- R-11. The console connects with one read-only role in a read-only transaction. It refuses to start when configured with `hap_executor`, `hap_decider` or the bootstrap user.
- R-12. The README role table and the integration privilege checks include `hap_viewer`.

### Demo

- R-13. `scripts/demo_agent.py`: uses only the public MCP tools. It creates three requests (two on A, one on B), waits until each is decided or expired, executes the approved ones and prints each reply. It reads its connection from the same environment as the MCP server.
- R-14. Compose services `console` (own secret directory with only the read role, plus read-only `decide/`; interactive) and `demo-agent` (MCP secret directory only).
- R-15. README "Quickstart (demo)", with the extended secrets snippet and a note on pointing Kiro's own MCP client at `python -m hap.mcp_server`. No MCP server is configured in this workspace.

### Tests

- R-16. N1: Textual `Pilot`, headless, against a fake data source and a fake decision runner. RED first, failing for the stated reason. Cases: pending first; time left from the injected database clock; `a`,`y` and `d`,`y` call the runner with `approve <id>` and `deny <id>`; `a` on a non-pending request does nothing and says so; `a` then a key other than `y` does nothing; a reply with `reason` is shown, a malformed or failed child shows `unavailable`; a password from the secret file never appears in a rendered screen or log; refusal of `hap_executor`, `hap_decider` and the bootstrap user; `demo_agent.py` argument handling and reply parsing with a fake MCP session.
- R-17. N2 in `tests/integration/test_console.py` (written, not run here): create through MCP, drive the console with `Pilot` against the real database, approve, check from a new connection (`hap_agent`) that the request is approved, execute through MCP, check exactly +1 on the counter (`hap_observer`). Also deny, refusal to act on an expired request, and `hap_viewer` privilege tests (every write fails, `SELECT` on `hap.approvals` fails, `EXECUTE` on `hap.decide_request` fails).
- R-18. All 255 existing tests still pass, none deselected or skipped.

### Amendment P2 (synthetic suite and the viewer role)

- R-19. `scripts/make_synthetic_secrets.py` also generates a `hap_viewer` password with the same rule as the other roles (every reserved character) and writes identical content to `bootstrap/hap_viewer` and `console/hap_viewer`. The synthetic integration test connects as `hap_viewer` with the `console` directory and reads one row, and a no-database unit test covers the generator. Nothing under `hap/`, `tests/support.py`, the compose files or `bridge/` changes.

### Amendment P3 (demo agent acts on approval, ghost panel)

- R-20. The demo agent acts per request. On each poll a request that is `approved` is executed in that same poll and its reply printed. A request that is `denied`, `expired`, `failed` or `executed` is printed once and no longer polled. It stops when no request is open or the polls run out; requests still open are reported as not decided. Each request is printed once per state change, not once per poll. This replaces the "waits, then executes" flow of R-13; the three requests (A, A, B), the public tools only, the nine-field reply check, the bounded polls and the exit codes are unchanged.
- R-21. The default `--interval` is 3 seconds.
- R-22. The MCP server's log is not shown by default: the server's stderr goes to the null device. `--server-log` lets it through as before. The agent's own errors still go to stderr. (`mcp==1.1.2` has no stderr parameter in `stdio_client`, so the server is started through a one-line launcher that redirects its file descriptor 2 before running `hap.mcp_server`.)
- R-23. Ghost panel (decoration only, no data, keys or timers): an original ASCII ghost beside or above the request table. At 120x30 it must not hide or shrink the table below 6 visible rows, the detail pane or the help line; it collapses when the terminal is narrower than 100 columns. At 160x40 the panel, table, detail and help are visible; at 90x30 table, detail and help are visible. It does not change what `a`, `d`, `y`, `r` or `q` do.
## Out of scope

TEAR and the bridge in the console; a web UI; authentication of the human beyond `hap.decide`; E2 "Sepulturero"; any change to the MCP tools or the reply shape.

### Amendment P4 (the ghost in Braille and colour)

- R-24. The ghost panel draws a silhouette in Unicode Braille (9 rows of 16 characters in U+2800 to U+28FF, 32 x 36 dots) for each of seven statuses (`idle`, `pending`, `approved`, `executed`, `denied`, `expired`, `failed`). The status shows in the eyes, the dot density and the text colour of the panel (`#rrggbb`, seven distinct colours). `ghost_art(status)` is the rows, an empty line and the caption indented by three spaces; `ghost_color(status)` is the colour; any other status or `None` gives `idle`. The panel colour is set at start-up and every time the ghost is updated. Still decoration only: no data, no keys, no timers. Nothing else in `app.py` changes and the existing ghost tests stay green unchanged. The `no-any-return` mypy error of the `visible` test helper is fixed without weakening the check.
- R-25. The ghost blinks (Block B). `BLINK` holds one closed-eye frame per status (only the eye window differs from `ART`; `expired` does not blink) and `ghost_blink_art(status)` returns it in the shape of `ghost_art`. `ConsoleApp` takes `blink_interval: float | None = 5.0` and `blink_duration: float = 0.15`; with `None` there is no timer. `blink()` shows the blink frame for the current status and schedules `unblink()` after `blink_duration`; `unblink()` shows the open frame again. The colour does not change during a blink, and a change of selection or status shows the open frame of the new status at once. Nothing happens while the ghost is hidden. The timer never touches the table, the detail, the status line, the keys or the data source, and never calls the decision runner. This amends the "no timers" rule of R-23 for the ghost panel only.

### Amendment P5 (Kiro as the governed agent)

- R-26. The repository ships one Kiro custom agent, `.kiro/agents/ghostface-agent.json`, so that Kiro can act as the governed agent with only the three HAP tools. It defines `mcpServers.hap` as a stdio server started with `docker compose run --rm -T --no-deps demo-agent python -m hap.mcp_server` (the service that mounts only the MCP secret directory), `tools` is exactly `["@hap"]`, and it has no `allowedTools`, no `permissions` beyond `@hap`, and no secret, password, absolute path, `decide/` or `hap.decide` anywhere in the file. `HAP_SECRETS_BASE` comes from the user's environment. A no-database unit test reads the file. The README says how to use the agent and that the separation holds only if the agent has no shell or file tools. Nothing under `hap/`, `scripts/`, `bridge/`, the Compose files, other tests or `.kiro/steering/` changes.
- R-27. Exception to the working rule "do not configure any MCP server in the workspace", granted by the Núcleo for this amendment only. It covers exactly one file, `.kiro/agents/ghostface-agent.json`, whose `mcpServers` holds only the `hap` server of R-26 and whose `tools` are exactly `["@hap"]`. The builder does not switch to that agent, run it or start its server. The rule stays in force for everything else: no `.kiro/settings/mcp.json`, no MCP entry in any other agent or configuration, and none for the builder's own agent. Because of R-26, the README no longer says that no MCP server is configured in the repository; it says that the only one is the `hap` server of this agent file.
