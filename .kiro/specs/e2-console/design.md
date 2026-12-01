# Design: GF-01-E2-TUI, the human console

## Layout

```
hap/console/
  __init__.py
  __main__.py     entry point of `python -m hap.console`
  main.py         environment, role check, wiring; prints fixed messages only
  model.py        pure: rows, snapshot, ordering, short id, time left, ConsoleData and DecisionRunner protocols
  roles.py        validate_read_role
  data.py         PgConsoleData: read-only psycopg access as the viewer role
  runner.py       SubprocessDecisionRunner and parse_decision_reply
  app.py          ConsoleApp (Textual)
scripts/demo_agent.py
tests/unit/test_console_*.py, tests/unit/test_demo_agent.py
tests/integration/test_console.py     N2
```

## Seams for N1

`ConsoleApp(data: ConsoleData, runner: DecisionRunner, refresh_interval=1.0)`. `ConsoleData.snapshot()` returns the database clock (`db_now`), counters and the request rows; `history(id)` returns the history rows. `DecisionRunner.decide(action, id)` returns `Decision(ok, text)`. Nothing in `app.py` imports psycopg, `subprocess` or the host clock. Time left is `expires_at - snapshot.db_now`.

## Console behaviour

- Layout: header Static (title, DB clock, counters), DataTable (row cursor), detail Static, status Static, key help line. Rows are ordered by `order_requests` (pending first, then `created_at` descending, at most 50) whatever the source returns. Selection is kept by request id across refreshes.
- Refresh: `refresh_data()` runs the blocking source calls in a thread (`asyncio.to_thread`), at mount, every `refresh_interval` seconds and on `r`. A source failure shows `unavailable` in the status bar; the exception text is never rendered or logged, only its class name.
- Keys are handled in the App's `on_key` as a small state machine (idle, awaiting confirmation). `a` or `d`: if the selected request is not pending, the status bar says "Not pending (<status>): nothing to approve|deny" and nothing else happens. Otherwise the app records (action, request id) and asks for `y`. The next key: `y` runs the decision for the id captured at that moment; any other key cancels ("Cancelled"). A decision for an id that is no longer pending is refused by `hap.decide` itself, which is the guard of record.
- Status bar text: `<action> <short id>: <reason>`, with the reply's `outcome` when `reason` is null. Failure of the child gives `unavailable`.

## Decision runner

`SubprocessDecisionRunner(decide_secret_dir, env)` runs `python -m hap.decide <action> <id>` with `asyncio.create_subprocess_exec`, a 30 s timeout, and an environment made only of `PATH` (and `SYSTEMROOT` on Windows), `HAP_DB_HOST`, `HAP_DB_PORT`, `HAP_DB_NAME` and `HAP_SECRET_DIR=<decide dir>`. The console's own secret directory is not passed. `parse_decision_reply(returncode, stdout, stderr)` accepts exactly the nine public fields, `reason` in `hap.models.REASONS` or null, and an outcome string; anything else is `unavailable`.

## Read access and roles

- `hap/bootstrap/schema.py` gains `VIEWER_ROLE`, `VIEWER_GRANTS` (USAGE on the schema, SELECT on the three tables; no grant on `hap.approvals`, no function). `BOOTSTRAP_STATEMENTS` and `LOGIN_ROLES` are unchanged, so the E1 unit tests keep their meaning.
- `hap/bootstrap/main.py`: if the file `hap_viewer` exists in `HAP_SECRET_DIR`, its password is read the same way, the role is created with `role_setup_statement` and `VIEWER_GRANTS` run after `BOOTSTRAP_STATEMENTS`, in the same transaction. If it does not exist, one line says so and nothing else changes. This is how R-10 and "the 255 existing tests still pass" both hold: the existing bootstrap tests give exactly four role files.
- Console role: `HAP_CONSOLE_ROLE` (default `hap_viewer`). `validate_read_role` accepts `hap_viewer` (option V) and `hap_agent` (option A, documented only) and refuses `hap_executor`, `hap_decider`, the bootstrap user (`HAP_BOOTSTRAP_USER`, default `postgres`) and anything else, before any secret file is read.
- `PgConsoleData` opens the connection with `hap.db.connection_params`, sets `read_only = True`, and reads inside one transaction per refresh. Queries use the database clock (`clock_timestamp()`).

## Demo

`scripts/demo_agent.py` has `parse_args`, `parse_reply` and `run_demo(session, ...)`, so a fake MCP session tests it. It waits by polling `get_request` a bounded number of times (`--timeout`/`--interval`), so it uses no clock. Compose: the `console` service has `stdin_open` and `tty`, mounts `console/` and `decide/` read-only; `demo-agent` mounts `mcp/` only. The image also copies `scripts/`.

## Risks

- Textual key handling: the DataTable consumes arrow keys; `on_key` of the App sees the other keys because they bubble. N1 drives it with `Pilot`.
- Bootstrap compatibility: an environment without the `hap_viewer` file gets no viewer role, and the console says it cannot connect. The README snippet creates the file.
- A decision in flight: refresh continues, the decision is awaited in the key handler and the table refreshes right after.
