# Human Authority Preflight (HAP)

Ghostface is a human-authority preflight system for AI coding agents. An agent requests an operation on a governed resource; a human decides; only then may the agent execute that exact request, once, before it expires.

This repository implements three pieces of the Ghostface system, with one conformance operation: incrementing synthetic counters A or B.

- **E1: Consent Gateway Core**: the request, decision and execution workflow, enforced in PostgreSQL (`hap/`).
- **E2: Human Console**: a terminal UI where the human sees what agents ask for and decides with one key (`hap/console/`), with a ghost that watches the selected request; a scripted demo agent (`scripts/demo_agent.py`); and a Kiro custom agent that can only use HAP's tools (`.kiro/agents/ghostface-agent.json`).
- **TB1: HAP to TEAR evidence bridge**: seals the record of one consent request in a chain of TEAR, a separate tamper-evident recorder, so that anyone can check it offline later (`bridge/`, see [`bridge/README.md`](bridge/README.md)).

## Features

- **Request-approval-execute workflow**: Agents request operations, humans approve or deny, agents execute approved requests
- **Time-bound approvals**: Requests expire after a configurable TTL (default 90 seconds)
- **Single execution (design goal)**: The approval is consumed in the same database transaction as the effect, under row locks, and a retry of an executed request returns the stored result. Covered by integration tests C-03, C-04 and C-08 (two concurrent executions consume the approval once), which pass in the owner's integration environment
- **Approval binding**: An approval row references its request through a composite foreign key over request id, operation and target, so the database refuses an approval for a different target. This is a database constraint, not cryptography. Parameters are not part of the key; the target is derived from them when the request is created
- **Role-based security**: Separate database roles for executor, agent, observer and decider
- **Invocation history (partially verified)**: Creations, reads, executions, replays and rejections write insert-only history rows that are committed with the reply; invocations on unknown requests and invalid inputs go to a separate, capped orphan table. The record of a rolled-back invocation is written in a separate, later transaction with its own bounded wait; if it cannot be written, the reply says so (`rolled back; invocation not recorded`) instead of claiming a record that does not exist. The integration tests for rejections, replays, unknown requests and contention pass in the owner's integration environment
- **MCP interface**: Standard Model Context Protocol server for agent integration

## Architecture

The design uses three separate processes with separate database roles. They are not isolated at operating-system level; the separation is by process and by database grants:

1. **MCP Server** (`hap.mcp_server`) — Agent-facing interface (read-only on approvals)
2. **Decision CLI** (`hap.decide`) — Human-facing approval/denial interface (never exposed to agents)
3. **Observer** (`hap.observe`) — Read-only monitoring interface
4. **Console** (`hap.console`) - Terminal UI for the human: reads as `hap_viewer`, decides through the `hap.decide` child process

All state is stored in PostgreSQL with role-based access control enforcing security at the data layer.

## Requirements

- Python 3.12+ (to run the unit tests outside Docker)
- PostgreSQL 17+ (for integration tests only; not required for unit tests)
- Docker with the Compose plugin, `docker compose`, version 2 or later (for integration tests and demos 1 and 2; those demos need nothing else on the host)
- For the bridge only: Node.js 24, a Linux ext4 filesystem, PostgreSQL 16 for TEAR, and TEAR itself (see [`bridge/README.md`](bridge/README.md))

## Installation

```bash
# Clone the repository
git clone https://github.com/ArkonysDevJ/human-authority-preflight.git
cd human-authority-preflight

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install package with development dependencies
pip install -e ".[dev]"
```

## Quickstart (demo)

There are three demos. The first two need only Docker with the Compose plugin (`docker compose`, version 2 or later) and a Linux shell (the owner ran them under WSL 2 on Windows); the images are built from this repository on the first run. The third, the evidence bridge, has extra requirements and is optional.

The owner also ran demos 1 and 2 on a clean Ubuntu 24.04 machine under WSL 2, following only these steps, with Docker Engine 29.10.1, Docker Compose v5.8.1 and Kiro CLI 3.8.1.

| Demo | What it shows | Needs |
| --- | --- | --- |
| 1. Scripted agent | An agent asks, a human decides with one key in the console, the agent executes | Docker |
| 2. Kiro CLI | Kiro itself as the governed MCP client, limited to HAP's three tools | Docker, Kiro CLI |
| 3. Evidence bridge (TB1) | The record of one request sealed in a TEAR chain and checked offline | Linux on ext4, Node.js 24, PostgreSQL 16, TEAR |

### Setup for demos 1 and 2

```bash
git clone https://github.com/ArkonysDevJ/human-authority-preflight.git
cd human-authority-preflight
```

Generate the secrets with the snippet in "1. Secrets" below. It creates one directory per service outside the repository, including `console/` and the `hap_viewer` password, and sets `HAP_SECRETS_BASE`; export that variable again in every new terminal. Then start the database and create the schema and roles:

```bash
docker compose up -d db
docker compose run --rm bootstrap
```

Read-access option V (used here) needs the secret file `hap_viewer` in the bootstrap directory. Without it, bootstrap prints that the role was not created and the console cannot connect.

### Demo 1: HAP with the scripted agent (no Kiro)

```bash
docker compose run --rm console        # terminal 1
docker compose run --rm demo-agent     # terminal 2
```

The console is a terminal UI (`python -m hap.console`, built with Textual). It reads with the read-only role `hap_viewer` and decides only by running `python -m hap.decide` as a child process, so the only path to a decision is still `hap.decide_request` through `hap_decider`.

In terminal 1 the three requests of the demo agent appear as pending. Select one with the arrow keys, press `a` (approve) or `d` (deny), then `y` to confirm. `r` refreshes and `q` quits. The view refreshes every second and the time left is read from the database clock. The demo agent polls every 3 seconds (--interval), executes each request in the same poll in which it sees it approved, and prints each state change once. The MCP server's own log is hidden unless you pass --server-log.

### Demo 2: Kiro CLI as a real MCP client

The repository ships a Kiro custom agent, `.kiro/agents/ghostface-agent.json`, whose only tools are HAP's. If Kiro CLI is not installed, install it and sign in; on Linux its installer needs `curl` and `unzip` (on Ubuntu: `sudo apt-get install -y curl unzip`):

```bash
curl -fsSL https://cli.kiro.dev/install | bash
```

Keep the console open in terminal 1. In terminal 2, from the repository root and with `HAP_SECRETS_BASE` exported, start Kiro CLI with that agent:

```bash
kiro-cli chat --agent ghostface-agent
```

Check with `/tools` that only `request_operation`, `get_request` and `execute_request` are listed. The input schema of `request_operation` lists the catalog operations and their parameters, so the agent does not have to guess them. Then ask it, for example, to increment counter A, and approve or deny the request in the console. The agent starts the MCP server with `docker compose run --rm -T --no-deps demo-agent python -m hap.mcp_server`, a service that mounts only the MCP secret directory. The separation holds only if the agent has no shell or file tools, because a shell on the same machine could read the decision secret; do not run this with Kiro's default agent. The only MCP server configured in this repository is the `hap` server in that agent file.

When you are done with demos 1 and 2, `docker compose down -v` removes the containers and the demo database. The secrets directory stays where you created it.

### Demo 3: evidence bridge with TEAR (optional)

Run it after demo 1 or 2, before `docker compose down -v`, while the demo database still holds a decided request. The bridge (`bridge/`, TypeScript) exports the record of that request, imports it into a chain of TEAR, a separate tamper-evident recorder, seals the chain and checks it offline, from copies. It is not part of the Docker test build. Extra requirements: Linux on an ext4 filesystem, Node.js 24, and a PostgreSQL 16 database for TEAR (never HAP's database).

TEAR is a separate public repository, also AGPL-3.0: <https://github.com/ArkonysDevJ/tamper-evident-agent-recorder>. TB1 was validated against commit `996e543302a88c30b530b91c6c393f7151a8885f`. Use that commit, not whatever `main` points to, and check it before building. From the repository root:

```bash
git clone https://github.com/ArkonysDevJ/tamper-evident-agent-recorder.git .tear
git -C .tear checkout --detach 996e543302a88c30b530b91c6c393f7151a8885f
test "$(git -C .tear rev-parse HEAD)" = 996e543302a88c30b530b91c6c393f7151a8885f && echo TEAR_COMMIT_OK
(cd .tear && npm ci --ignore-scripts && npx tsc --declaration)
(cd bridge && npm install --ignore-scripts && npx tsc)
```

`.tear/` is ignored by Git. The demo database publishes no port; on Linux the bridge can reach it at the container's address on the Compose network, with the read-only roles `hap_agent` and `hap_observer`, whose passwords the secrets snippet already wrote to the `tests/` directory:

```bash
export HAP_DB_HOST=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$(docker compose ps -q db)")
export HAP_DB_PORT=5432 HAP_DB_NAME=hap HAP_SECRET_DIR="$HAP_SECRETS_BASE/tests"
```

The TEAR database, the pepper, the checkpoint directory and the four commands (`export`, `import`, `seal`, `check`) are described in [`bridge/README.md`](bridge/README.md). The owner validated TB1 in his own integration environment; these steps for the demo database were not part of the jury simulation.

Accepted scope: one exported record can be sealed and later checked from copies; the check reports whether the import is anchored by a timestamp. It is an import after the fact, not live recording: it does not prove that a HAP effect happened, and it makes no claim of completeness.

## Running Unit Tests (N1)

Unit tests require no database or Docker and can be run in the workspace:

```bash
# Run all unit tests
python -m pytest tests/unit

# Run linter
python -m ruff check .

# Run type checker
python -m mypy hap
```

## Running Integration Tests (N2)

Integration tests need Docker Compose. The builder does not run them; the Núcleo does.

### 1. Secrets

Each service mounts its own directory. Each file is named exactly like the login role, has no extension and holds that role's password. A single trailing newline is removed; nothing else is altered.

```bash
export HAP_SECRETS_BASE=$HOME/hap-secrets     # any directory outside the repository
umask 077
for d in db bootstrap mcp decide observe console tests; do mkdir -p "$HAP_SECRETS_BASE/$d"; done
pw() { head -c 24 /dev/urandom | base64 | tr -d '\n'; }
POSTGRES=$(pw); EXECUTOR=$(pw); AGENT=$(pw); OBSERVER=$(pw); DECIDER=$(pw); VIEWER=$(pw)
printf '%s' "$POSTGRES" > "$HAP_SECRETS_BASE/db/postgres"
printf '%s' "$POSTGRES" > "$HAP_SECRETS_BASE/bootstrap/postgres"
printf '%s' "$EXECUTOR" > "$HAP_SECRETS_BASE/bootstrap/hap_executor"
printf '%s' "$AGENT"    > "$HAP_SECRETS_BASE/bootstrap/hap_agent"
printf '%s' "$OBSERVER" > "$HAP_SECRETS_BASE/bootstrap/hap_observer"
printf '%s' "$DECIDER"  > "$HAP_SECRETS_BASE/bootstrap/hap_decider"
printf '%s' "$VIEWER"   > "$HAP_SECRETS_BASE/bootstrap/hap_viewer"
printf '%s' "$VIEWER"   > "$HAP_SECRETS_BASE/console/hap_viewer"
printf '%s' "$EXECUTOR" > "$HAP_SECRETS_BASE/mcp/hap_executor"
printf '%s' "$DECIDER"  > "$HAP_SECRETS_BASE/decide/hap_decider"
printf '%s' "$OBSERVER" > "$HAP_SECRETS_BASE/observe/hap_observer"
printf '%s' "$EXECUTOR" > "$HAP_SECRETS_BASE/tests/hap_executor"
printf '%s' "$AGENT"    > "$HAP_SECRETS_BASE/tests/hap_agent"
printf '%s' "$OBSERVER" > "$HAP_SECRETS_BASE/tests/hap_observer"
printf '%s' "$DECIDER"  > "$HAP_SECRETS_BASE/tests/hap_decider"
```

### 2. Run the main suite

Needs only `HAP_SECRETS_BASE` (step 1). `HAP_SYNTH_BASE` is not used and may be unset.

```bash
docker compose config -q
docker compose run --rm tests
docker compose down -v
```

This starts PostgreSQL 17, runs `python -m hap.bootstrap` on the empty database, then runs `tests/integration`: second bootstrap keeps counters, roles and privileges seen from a separate connection, MCP initialization with exactly three tools, and the observer process.

### 3. Run the synthetic-password suite

Passwords with reserved characters (`@ : / ? # % ' " \` and a space) are generated at test time and never committed. They use a separate PostgreSQL cluster because roles are cluster-wide, defined in `compose.synthetic.yaml`. This mode needs only `HAP_SYNTH_BASE`; `HAP_SECRETS_BASE` is not used and may be unset.

```bash
export HAP_SYNTH_BASE=$(mktemp -d)
python scripts/make_synthetic_secrets.py "$HAP_SYNTH_BASE"
docker compose -f compose.synthetic.yaml config -q
docker compose -f compose.synthetic.yaml run --rm tests_synth
docker compose -f compose.synthetic.yaml down -v
rm -rf "$HAP_SYNTH_BASE"
```

## Configuration

All configuration is provided through environment variables and secret files, never from the repository.

### Environment Variables

- `HAP_DB_HOST`: PostgreSQL host. **Required, no default.**
- `HAP_DB_PORT`: PostgreSQL port. **Required, no default.**
- `HAP_DB_NAME`: database name. **Required, no default.**
- `HAP_SECRET_DIR`: directory with the secret files. Required.
- `HAP_REQUEST_TTL_SECONDS`: request time-to-live in seconds (default: 90, max: 86400).
- `HAP_BOOTSTRAP_USER`: database administrator used by bootstrap (default: `postgres`).
- `HAP_DECIDE_SECRET_DIR`: console only. The decision service's secret directory, passed to the `hap.decide` child process as its `HAP_SECRET_DIR`.
- `HAP_CONSOLE_ROLE`: console only. The read-only role it connects as (default: `hap_viewer`). The console refuses `hap_executor`, `hap_decider` and the bootstrap user.

If a required variable is missing, the process exits non-zero and the message names it. Exception: `python -m hap.decide` prints its public reply shape with `reason: "unavailable"` and does not name the missing variable.

### Secret Files

Each file in `HAP_SECRET_DIR` is named exactly like the login role it belongs to, with no extension (for example `hap_executor`). Its content is the role password. Each process reads only the file of the role it connects as:

| Process | Connects as | Reads |
| --- | --- | --- |
| `python -m hap.mcp_server` | `hap_executor` | `hap_executor` |
| `python -m hap.decide` | `hap_decider` | `hap_decider` |
| `python -m hap.observe` | `hap_observer` | `hap_observer` |
| `python -m hap.bootstrap` | `HAP_BOOTSTRAP_USER` | `<HAP_BOOTSTRAP_USER>`, `hap_executor`, `hap_agent`, `hap_observer`, `hap_decider`, and `hap_viewer` when that file exists (the viewer role is created only then) |
| `python -m hap.console` | `hap_viewer` | `hap_viewer` (its own `HAP_SECRET_DIR`). The child `python -m hap.decide` reads `hap_decider` from `HAP_DECIDE_SECRET_DIR` |
| `scripts/demo_agent.py` | none; it starts `hap.mcp_server` | `hap_executor` (the MCP directory) |

Give each process its own directory containing only its files.

## Usage

### Bootstrap Database

```bash
export HAP_DB_HOST=localhost HAP_DB_PORT=5432 HAP_DB_NAME=hap
export HAP_SECRET_DIR=/path/to/bootstrap-secrets   # postgres, hap_executor, hap_agent, hap_observer, hap_decider
python -m hap.bootstrap
```

Bootstrap runs all its statements in one transaction. Every step is transactional in PostgreSQL, so there is no step that cannot be rolled back, and a failure leaves no partial schema. Running it again exits 0, creates nothing twice and keeps counter values. Passwords are set only for roles that the run creates. They travel as bound parameters of `set_config` and never appear in a statement text.
### Run MCP Server

```bash
# MCP server over stdio
python -m hap.mcp_server
```

The server exposes three MCP tools:
- `request_operation` — Create a pending request
- `get_request` — Read request state
- `execute_request` — Execute an approved request

### Approve or Deny Requests

```bash
# Approve a request
python -m hap.decide approve <request_id>

# Deny a request
python -m hap.decide deny <request_id>
```

### Human Console

```bash
export HAP_DB_HOST=localhost HAP_DB_PORT=5432 HAP_DB_NAME=hap
export HAP_SECRET_DIR=/path/to/console-secrets          # hap_viewer only
export HAP_DECIDE_SECRET_DIR=/path/to/decide-secrets    # hap_decider only
python -m hap.console
```

Keys: arrows select, `a` approve, `d` deny (each asks for `y`), `r` refresh, `q` quit. The console never writes to the database and never connects as `hap_decider`.

### Monitor Resource State

```bash
# Single read of counter values
python -m hap.observe

# Watch mode (updates every second)
python -m hap.observe --watch
```

## Conformance Criteria

E1 specifies 18 conformance criteria (C-01 to C-18).

Current verification status, in three levels: specified; demonstrated in the owner's environment (N2: the project owner's own runs, independent of the builder); and externally verified by the separate conformance verifier (`hap-conformance`).

This is a development state, not a release.

**E2 and TB1.** The human console (E2) was accepted by the project owner on 01/12/2026 at commit `4330ae6`, and its last two packages (the ghost panel drawn in Braille, and the Kiro custom agent) at commit `0a9e9fd`. At that commit, in the owner's integration environment: 369 unit tests, 82 integration tests (14 of them drive the console against the real database through public entry points, including the read-only role `hap_viewer`) and 2 synthetic-password tests, all passing; ruff and mypy on `hap` clean. In a later demo by the owner at the published commit `25079b6`, Kiro CLI running this agent discovered exactly the three HAP tools and executed a request that the owner had approved in the console. A second test agent with the same three tools, kept outside the repository, was told to execute a denied, a pending and an expired request; HAP rejected all three, and the counters showed no effect. In the owner's demo, approvals made in the console were executed by the demo agent and denials and expiries had no effect, as confirmed afterwards in the database. The evidence bridge (TB1) was accepted on 01/12/2026 at commit `0bd25f4`: its 39 unit tests and 7 end-to-end tests passed on Linux with TEAR's own PostgreSQL 16, and an independent check written by the owner, without bridge code, recomputed every digest of a sealed record and found exactly the expected chains and events. TB1 shows that one exported record can be sealed and checked; it does not record HAP's effects continuously and makes no claim of completeness.

**E1-P8.** Accepted by the project owner on 02/12/2026 at commit `247d236` and published as merge `75065d2`: the `request_operation` contract now publishes the operation catalog. Its input schema lists the catalog operations and the parameters of each, derived from `hap/catalog.py`, and its description names them, so an agent no longer has to guess an operation name. The server still validates every request; four invalid requests (an unknown operation, an invalid counter, an extra parameter and a missing counter) are rejected with the same reply as before and recorded as orphan invocations. At that commit, in the owner's integration environment: 394 unit tests, 87 integration tests and 2 synthetic-password tests passing, plus a separate check over the real MCP transport, written without builder code, that found the published catalog, the four rejections, exactly four new orphan records and no request created.

**E1.** E1 is **functionally closed** at commit `d6551ab` (accepted by the project owner on 30/11/2026): the corrective package E1-P7 fixed the open issue of C-10 and the test instruments of C-18, and no further corrective package is planned. That acceptance covers E1 at that commit; it is not a certification of the product and does not replace the external verification below.

Demonstrated in the owner's integration environment (PostgreSQL 17, Docker Compose, a fresh database per run, results observed through separate database roles after the producing process exited). At `d6551ab`: 255 unit tests, 68 integration tests with no exclusions, 2 synthetic-password tests and 4 scenarios written by the owner independently of the builder, all passing. Every containerised run ended with the real exit code 0 of the test process, without being stopped by the watchdog and without running out of memory:

- C-01 to C-04: pending and denied requests have no effect; one approval, exactly one effect; a retry returns the stored result.
- C-07 and C-09: the deadline is checked on the database clock after the last lock, including when execution waited on a resource lock past the deadline.
- C-06: a decision after the deadline is rejected. The integration test does not discriminate the exact boundary; the boundary is covered by unit tests and inspection of the SQL only.
- C-08: two concurrent executions consume the approval once.
- C-10: while another session holds a lock on the request, execution replies `rolled_back` without waiting for that lock to be released, with no effect on the counters and the approval left unconsumed; a later retry executes exactly once. The reply arrives within the two declared lock-wait bounds (3 s for the request row, 2 s for the follow-up record) plus processing time: 5.025 s was observed. The code before the fix was run as a control and reproduced the unbounded wait, with the blocking and blocked sessions identified in the database.
- C-11 and decision custody: actual write attempts show that `hap_decider` can only call `hap.decide_request`, that the gateway executor can no longer create approvals, and that only the executor can write the resource.
- C-13, C-14, C-17: exactly three tools with closed schemas; undeclared input is rejected with no effect; replies carry no internal diagnostics.
- C-16 (partial): rejections, replays and invocations on unknown requests are recorded.
- C-18: one leading BOM is accepted and any other leading bytes end the session, verified with a step-by-step protocol client.
- Privileges of `PUBLIC`: no privilege on the `hap` schema, its tables, columns, sequences or non-trigger functions (172 checks). The two trigger functions keep PostgreSQL's default `EXECUTE` for `PUBLIC`; a trigger function cannot be called directly, so this is recorded, not treated as a defect.

Known open issues:

- Transport end-of-stream anomaly: when the input stream is closed immediately after the requests, some replies can be lost. In a diagnostic run, a clean stream and a stream with a leading BOM behaved the same (3 of 5 runs completed, 2 of 5 ended early), so it is not specific to the BOM. It comes from the transport, not from the BOM handling; it is not fixed.
- An earlier test procedure sometimes ended with a timeout exit code (124) instead of the test result. It did not reappear in the E1-P7 runs; its cause is unknown.
- `hap.decide_request` has no bound on its own lock wait. Adding one is deferred hardening, after the current work.

Not yet demonstrated: C-05, C-12, C-15. External verification by the separate conformance verifier (`hap-conformance`) has not yet been performed.

The criteria cover:

- **C-01 to C-07**: Basic request lifecycle (pending, approval, denial, expiry)
- **C-08 to C-10**: Concurrency safety, lock handling, rollback behavior
- **C-11 to C-12**: Role-based security, insert-only history
- **C-13 to C-15**: MCP interface correctness, parameter validation, client disconnect handling
- **C-16 to C-18**: Invocation recording, error hygiene, BOM handling

See `.kiro/specs/e1-consent-core/requirements.md` for detailed criteria descriptions.

## Security Model

### Invariants

The design targets 10 invariants (GF-INV-01 to GF-INV-10). They are design goals, not demonstrated properties: only the criteria named in "Current verification status" above have passing tests, and independent verification has not been performed.

1. **Credential isolation**: the gateway executor is the only ordinary custodian of write credentials on the governed resource during operation; bootstrap and administration of the integration environment are the declared exceptions
2. **No effect without approval**: Operations require valid human approval
3. **Approval binding**: Approvals bound to request, operation, target, parameters
4. **Atomic consumption**: Approval consumed in same transaction as effect
5. **Fixed deadline**: Deadline set at request creation, not extended by approval
6. **Restricted agent surface**: No approve/deny, no SQL, no undeclared operations
7. **Complete history**: All invocations recorded (insert-only)
8. **Identity independence**: No reliance on agent identity or instructions
9. **No self-reports**: No trust in agent-provided status or outcomes
10. **Error hygiene**: No database details, paths or credentials in agent-facing errors

See `.kiro/steering/invariants.md` for complete invariant descriptions.

### Database Roles

| Role | Login | Privileges | Verified by tests |
|------|-------|------------|-------------------|
| `hap_executor` | yes | Read and update the resource; read, insert and update requests; read and update (consume) approvals, but no insert; insert history and orphan records | Unit tests check the grant text; integration tests that attempt the forbidden writes (`tests/integration/test_custody.py`) pass in the owner's integration environment |
| `hap_decider` | yes | `EXECUTE` on `hap.decide_request(uuid, boolean)` and `USAGE` on the schema; no privilege on any table | Grant text in unit tests; attempts by this role on every table fail as expected in the owner's integration environment |
| `hap_agent` | yes | Read-only on requests and history | Privilege-matrix check (E1-P1, `tests/support.py`) and write attempts on the resource fail as expected in the owner's integration environment |
| `hap_observer` | yes | Read-only on the resource and history | Same as `hap_agent` |
| `hap_viewer` | yes | `USAGE` on the schema and `SELECT` on requests, the resource and history; no write, no function, no `hap.approvals`. Created by bootstrap only when its secret file exists. Used by the console (read-access option V) | Grant text and bootstrap behaviour in unit tests. The privilege matrix (`tests/support.py`) and the write, approvals and `hap.decide_request` attempts in `tests/integration/test_console.py` pass in the owner's integration environment, also with synthetic passwords |
| `hap_decision_owner` | no | Owns `hap.decide_request`; can read and update requests and insert approvals only through that function | Grant text in unit tests; the function is exercised through `hap_decider` in the integration tests |

`hap.decide_request` runs with the privileges of `hap_decision_owner`, with a fixed `search_path`. It locks the request, rejects it unless it is pending, rejects it and records `expired` when the database clock is at or past the deadline, and otherwise records an approval bound to the request's id, operation and target. Altering the function owner requires a superuser, so bootstrap is run by the database administrator; that is one of the declared exceptions above.

## Provenance

This repository contains **new code written with Kiro CLI** for the Ghostface project. The initial E1 build used Claude Sonnet 4.5; E1-P1 and every later package (the rest of E1 up to E1-P8, TB1, and E2 with its correctives) used Claude Sonnet 5.5. Measured by lines inserted outside `LICENSE` and `README.md`, about 70% of the code came after E1-P1.

An earlier experimental prototype (`ghostface-testbed`, built with Codex) was used only as a reference for requirements and test criteria. **No code was copied** from that prototype or any other project.

All code in this repository, except the drawing noted below, was written specifically for this product by the Kiro builder instance, under work orders GF-01 (E1 and E2) and GF-02 (TB1).

**Not written with Kiro:** the drawing of the ghost in the console (the Braille frames in `hap/console/ghost.py`) was designed with Gemini in Antigravity and embedded unchanged by Kiro. **Prior work:** TEAR, the tamper-evident recorder used by the bridge, existed before this project. It is not modified or copied here; the bridge uses it pinned to commit `996e543` (see [`bridge/README.md`](bridge/README.md)).

The Núcleo authored commit `1071c55`, the commit that updates this README after `c422c4e`, the commit that updates it after `0a9e9fd`, the later commit that adds the three demos and the Kiro demo result, and the commit that states which model wrote each part (all documentation only).

## License

This project is licensed under the GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later).

See the [LICENSE](LICENSE) file for the complete license text.

### Runtime Dependency Licenses

| Dependency | Version | License |
|------------|---------|---------|
| mcp | 1.1.2 | MIT |
| psycopg | 3.2.3 | LGPL-3.0 |
| jsonschema | 4.23.0 | MIT |
| textual | 8.2.8 | MIT |

Development dependencies (pytest, ruff, mypy) are not part of the runtime and are licensed under MIT.

## Project Structure

```
.
├── .kiro/                      # Kiro configuration and specs
│   ├── agents/                 # ghostface-agent: Kiro as the governed agent (only the HAP tools)
│   ├── steering/               # Invariants and working rules
│   └── specs/                  # Requirements, design and tasks of every package (E1, E2, TB1)
├── hap/                        # Main package
│   ├── __init__.py
│   ├── catalog.py              # Operation catalog
│   ├── config.py               # Configuration loading
│   ├── db.py                   # Database connections
│   ├── models.py               # Data models
│   ├── validation.py           # Parameter validation
│   ├── errors.py               # Error handling
│   ├── executor.py             # Execution logic
│   ├── mcp_server/             # MCP server implementation
│   ├── decide/                 # Decision CLI
│   ├── console/                # Human console (Textual terminal UI)
│   ├── observe/                # Observer CLI
│   └── bootstrap/              # Database bootstrap
├── bridge/                     # HAP to TEAR evidence bridge (TypeScript, Node.js 24)
├── scripts/                    # Demo agent, synthetic secrets generator
├── tests/
│   ├── unit/                   # Unit tests (no database)
│   ├── integration/            # Integration tests (Docker Compose)
│   └── synthetic/              # Synthetic-password suite
├── compose.yaml                # Docker Compose configuration
├── compose.synthetic.yaml      # Separate cluster for the synthetic-password suite
├── pyproject.toml              # Python package configuration
├── LICENSE                     # AGPL-3.0 full text
└── README.md                   # This file
```

## Support

This is a development build under work orders GF-01 and GF-02. For questions or issues, contact the Núcleo (project owner).

## Contributing

This repository is part of an active work order and is not currently accepting external contributions.
