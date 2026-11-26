# Human Authority Preflight (HAP)

Ghostface is a human-authority preflight system for AI coding agents. An agent requests an operation on a governed resource; a human decides; only then may the agent execute that exact request, once, before it expires.

This repository implements **E1: Consent Gateway Core (P1)**, the foundational piece of the Ghostface system, with one conformance operation: incrementing synthetic counters A or B.

## Features

- **Request-approval-execute workflow**: Agents request operations, humans approve or deny, agents execute approved requests
- **Time-bound approvals**: Requests expire after a configurable TTL (default 90 seconds)
- **Exactly-once execution**: Approved requests execute once; retries return stored results
- **Approval binding**: Approvals are cryptographically bound to request, operation, target and parameters
- **Role-based security**: Separate database roles for executor, agent and observer
- **Complete audit trail**: All invocations recorded, including reads, retries and rejections
- **MCP interface**: Standard Model Context Protocol server for agent integration

## Architecture

Three isolated processes enforce the consent gateway invariants:

1. **MCP Server** (`hap.mcp_server`) — Agent-facing interface (read-only on approvals)
2. **Decision CLI** (`hap.decide`) — Human-facing approval/denial interface (never exposed to agents)
3. **Observer** (`hap.observe`) — Read-only monitoring interface

All state is stored in PostgreSQL with role-based access control enforcing security at the data layer.

## Requirements

- Python 3.12+
- PostgreSQL 17+ (for integration tests only; not required for unit tests)
- Docker and Docker Compose (for integration tests only)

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

Integration tests require Docker Compose and are designed to run in an isolated environment.

**Prerequisites:**
- Docker and Docker Compose installed
- Environment variable pointing to secrets directory:
  ```bash
  export HAP_SECRETS_BASE=/path/to/secrets
  ```
- Secrets directory structure:
  ```
  /path/to/secrets/
  ├── postgres.txt      # Superuser password
  ├── hap_executor.txt  # Executor role password
  ├── hap_agent.txt     # Agent role password
  └── hap_observer.txt  # Observer role password
  ```

**Run tests:**
```bash
docker compose run --rm tests
```

This will:
1. Start a PostgreSQL 17 container
2. Bootstrap the database schema and roles
3. Run the integration test suite
4. Exit with non-zero code on any failure

## Configuration

All configuration is provided via environment variables and secret files, never from the repository.

### Environment Variables

- `HAP_DB_HOST` — PostgreSQL host (default: localhost)
- `HAP_DB_PORT` — PostgreSQL port (default: 5432)
- `HAP_DB_NAME` — Database name (default: hap)
- `HAP_SECRET_DIR` — Directory containing role password files
- `HAP_REQUEST_TTL_SECONDS` — Request time-to-live in seconds (default: 90, max: 86400)

### Secret Files

The `HAP_SECRET_DIR` must contain one file per database role:
- `hap_executor.txt` — Password for the executor role
- `hap_agent.txt` — Password for the agent role (used by MCP server)
- `hap_observer.txt` — Password for the observer role

## Usage

### Bootstrap Database

```bash
# Set required environment variables
export HAP_DB_HOST=localhost
export HAP_DB_PORT=5432
export HAP_DB_NAME=hap
export HAP_SECRET_DIR=/path/to/secrets
export HAP_EXECUTOR_PASSWORD=executor_pass
export HAP_AGENT_PASSWORD=agent_pass
export HAP_OBSERVER_PASSWORD=observer_pass

# Run bootstrap (idempotent)
python -m hap.bootstrap
```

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

E1 implements 18 conformance criteria (C-01 to C-18) covering:

- **C-01 to C-07**: Basic request lifecycle (pending, approval, denial, expiry)
- **C-08 to C-10**: Concurrency safety, lock handling, rollback behavior
- **C-11 to C-12**: Role-based security, insert-only history
- **C-13 to C-15**: MCP interface correctness, parameter validation, client disconnect handling
- **C-16 to C-18**: Invocation recording, error hygiene, BOM handling

See `.kiro/specs/e1-consent-core/requirements.md` for detailed criteria descriptions.

## Security Model

### Invariants

The system enforces 10 invariants (GF-INV-01 to GF-INV-10):

1. **Credential isolation**: Only the executor holds write credentials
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

| Role | Purpose | Permissions |
|------|---------|-------------|
| `hap_executor` | Gateway execution engine | Read/write requests, approvals, resource; insert history |
| `hap_agent` | Agent-reachable identity | Read-only on requests and history |
| `hap_observer` | Monitoring | Read-only on resource and history |

## Provenance

This repository contains **new code written with Kiro** (Claude Sonnet 4.5) for the Ghostface project.

An earlier experimental prototype (`ghostface-testbed`, built with Codex in 2021-2022) was used only as a **reference for requirements and test criteria**. **No code was copied** from that prototype or any other project.

All code in this repository was written specifically for this product by the Kiro builder instance as part of work order GF-01-E1.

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
