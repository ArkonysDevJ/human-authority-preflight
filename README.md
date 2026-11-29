# Human Authority Preflight (HAP)

Ghostface is a human-authority preflight system for AI coding agents. An agent requests an operation on a governed resource; a human decides; only then may the agent execute that exact request, once, before it expires.

This repository implements **E1: Consent Gateway Core (P1)**, the foundational piece of the Ghostface system, with one conformance operation: incrementing synthetic counters A or B.

## Features

- **Request-approval-execute workflow**: Agents request operations, humans approve or deny, agents execute approved requests
- **Time-bound approvals**: Requests expire after a configurable TTL (default 90 seconds)
- **Single execution (design goal)**: The approval is consumed in the same database transaction as the effect, under row locks, and a retry of an executed request returns the stored result. Covered by integration tests C-03 and C-04; the concurrent case (C-08) is not yet verified
- **Approval binding**: An approval row references its request through a composite foreign key over request id, operation and target, so the database refuses an approval for a different target. This is a database constraint, not cryptography. Parameters are not part of the key; the target is derived from them when the request is created
- **Role-based security**: Separate database roles for executor, agent, observer and decider
- **Invocation history (implemented, not yet verified)**: Creations, reads, executions, replays and rejections write insert-only history rows that are committed with the reply; invocations on unknown requests and invalid inputs go to a separate, capped orphan table. The tests for this are written but have not yet been run in the owner's integration environment
- **MCP interface**: Standard Model Context Protocol server for agent integration

## Architecture

The design uses three separate processes with separate database roles. They are not isolated at operating-system level; the separation is by process and by database grants:

1. **MCP Server** (`hap.mcp_server`) — Agent-facing interface (read-only on approvals)
2. **Decision CLI** (`hap.decide`) — Human-facing approval/denial interface (never exposed to agents)
3. **Observer** (`hap.observe`) — Read-only monitoring interface

All state is stored in PostgreSQL with role-based access control enforcing security at the data layer.

## Requirements

- Python 3.12+
- PostgreSQL 17+ (for integration tests only; not required for unit tests)
- Docker and Docker Compose (for integration tests only; run by the Núcleo)

## Installation

```bash
# Clone the repository
git clone <repository-url>
cd HapWorkspace

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install package with development dependencies
pip install -e ".[dev]"
```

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
for d in db bootstrap mcp decide observe tests; do mkdir -p "$HAP_SECRETS_BASE/$d"; done
pw() { head -c 24 /dev/urandom | base64 | tr -d '\n'; }
POSTGRES=$(pw); EXECUTOR=$(pw); AGENT=$(pw); OBSERVER=$(pw); DECIDER=$(pw)
printf '%s' "$POSTGRES" > "$HAP_SECRETS_BASE/db/postgres"
printf '%s' "$POSTGRES" > "$HAP_SECRETS_BASE/bootstrap/postgres"
printf '%s' "$EXECUTOR" > "$HAP_SECRETS_BASE/bootstrap/hap_executor"
printf '%s' "$AGENT"    > "$HAP_SECRETS_BASE/bootstrap/hap_agent"
printf '%s' "$OBSERVER" > "$HAP_SECRETS_BASE/bootstrap/hap_observer"
printf '%s' "$DECIDER"  > "$HAP_SECRETS_BASE/bootstrap/hap_decider"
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

If a required variable is missing, the process exits non-zero and the message names it.

### Secret Files

Each file in `HAP_SECRET_DIR` is named exactly like the login role it belongs to, with no extension (for example `hap_executor`). Its content is the role password. Each process reads only the file of the role it connects as:

| Process | Connects as | Reads |
| --- | --- | --- |
| `python -m hap.mcp_server` | `hap_executor` | `hap_executor` |
| `python -m hap.decide` | `hap_decider` | `hap_decider` |
| `python -m hap.observe` | `hap_observer` | `hap_observer` |
| `python -m hap.bootstrap` | `HAP_BOOTSTRAP_USER` | `<HAP_BOOTSTRAP_USER>`, `hap_executor`, `hap_agent`, `hap_observer`, `hap_decider` |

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

### Monitor Resource State

```bash
# Single read of counter values
python -m hap.observe

# Watch mode (updates every second)
python -m hap.observe --watch
```

## Conformance Criteria

E1 specifies 18 conformance criteria (C-01 to C-18).

Current verification status: C-01 to C-04 are covered by the integration suite and pass in the owner's integration environment using PostgreSQL 17. Independent external conformance verification has not yet been performed. The remaining criteria are not yet fully implemented or verified.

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
| `hap_executor` | yes | Read and update the resource; read, insert and update requests; read and update (consume) approvals, but no insert; insert history and orphan records | Unit tests check the grant text; integration tests that attempt the forbidden writes are written (`tests/integration/test_custody.py`) and have not yet been run in the owner's environment |
| `hap_decider` | yes | `EXECUTE` on `hap.decide_request(uuid, boolean)` and `USAGE` on the schema; no privilege on any table | Same: grant text in unit tests; attempts by this role on every table are written, not yet run |
| `hap_agent` | yes | Read-only on requests and history | A privilege-matrix check exists (E1-P1, `tests/support.py`); write attempts are written, not yet run |
| `hap_observer` | yes | Read-only on the resource and history | Same as `hap_agent` |
| `hap_decision_owner` | no | Owns `hap.decide_request`; can read and update requests and insert approvals only through that function | Grant text in unit tests only |

`hap.decide_request` runs with the privileges of `hap_decision_owner`, with a fixed `search_path`. It locks the request, rejects it unless it is pending, rejects it and records `expired` when the database clock is at or past the deadline, and otherwise records an approval bound to the request's id, operation and target. Altering the function owner requires a superuser, so bootstrap is run by the database administrator; that is one of the declared exceptions above.

## Provenance

This repository contains **new code written with Kiro** (Claude Sonnet 4.5) for the Ghostface project.

An earlier experimental prototype (`ghostface-testbed`, built with Codex) was used only as a reference for requirements and test criteria. **No code was copied** from that prototype or any other project.

All code in this repository was written specifically for this product by the Kiro builder instance as part of work order GF-01-E1.

E1-P1 and later packages use Claude Sonnet 5.5.

The Núcleo authored commit `1071c55` (documentation only).

## License

This project is licensed under the GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later).

See the [LICENSE](LICENSE) file for the complete license text.

### Runtime Dependency Licenses

| Dependency | Version | License |
|------------|---------|---------|
| mcp | 1.1.2 | MIT |
| psycopg | 3.2.3 | LGPL-3.0 |
| jsonschema | 4.23.0 | MIT |

Development dependencies (pytest, ruff, mypy) are not part of the runtime and are licensed under MIT.

## Project Structure

```
.
├── .kiro/                      # Kiro configuration and specs
│   ├── steering/               # Invariants and working rules
│   └── specs/e1-consent-core/  # E1 requirements, design, tasks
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
│   ├── observe/                # Observer CLI
│   └── bootstrap/              # Database bootstrap
├── tests/
│   ├── unit/                   # Unit tests (no database)
│   └── integration/            # Integration tests (Docker Compose)
├── compose.yaml                # Docker Compose configuration
├── pyproject.toml              # Python package configuration
├── LICENSE                     # AGPL-3.0 full text
└── README.md                   # This file
```

## Support

This is a development build under work order GF-01-E1. For questions or issues, contact the Núcleo (project owner).

## Contributing

This repository is part of an active work order and is not currently accepting external contributions.
