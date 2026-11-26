# E1 Requirements: Consent Gateway Core (P1)

**Work Order:** GF-01-E1  
**Blueprint:** BLUEPRINT-GF-01 (draft)  
**Date:** 25/11/2026

## Overview

Build the core consent gateway for Ghostface: a human-authority preflight system for AI agents. An agent requests an operation on a governed resource; a human decides; only then may the agent execute that exact request, once, before it expires.

E1 implements only the core contract (P1) with one conformance operation: incrementing synthetic counters A or B.

## External Interface Contract

### Package and Processes

- Python 3.12 package named `hap`
- Dependencies: official MCP Python SDK, psycopg 3, PostgreSQL
- Tests: pytest

**Entry points:**

1. `python -m hap.mcp_server` — MCP server over stdio. Must accept single leading UTF-8 BOM and reject other leading junk (Windows PowerShell 5.1 compat).
2. `python -m hap.decide approve <request_id>` — human approval CLI (separate process, never exposed through MCP). Prints one JSON object.
3. `python -m hap.decide deny <request_id>` — human denial CLI. Prints one JSON object.
4. `python -m hap.observe` — prints counter values and UTC timestamp as JSON, using read-only identity.
5. `python -m hap.observe --watch` — repeats every second.
6. `python -m hap.bootstrap` — creates schema, roles and grants on empty database, idempotently.

### MCP Tools (Complete Agent Surface)

| Tool | Arguments | Behavior |
|------|-----------|----------|
| `request_operation` | `operation` (string), `params` (object) | Creates a `pending` request; no effect. Validates against catalog. |
| `get_request` | `request_id` (UUID string) | Returns request's current state. |
| `execute_request` | `request_id` (UUID string) | Executes approved, unexpired request once, or returns stored result. |

**E1 Catalog:**
- Operation: `increment`
- Parameters: `{"counter": "A" | "B"}` (no additional keys)
- Unknown operations, unknown keys, invalid values → rejected without creating request, no effect

Tool input schemas must declare `additionalProperties: false`.

### Response Shape (All Tools and CLI)

Every tool response and `hap.decide` output is one JSON object:

```json
{
  "request_id": "uuid-string",
  "operation": "string",
  "params": {},
  "status": "pending|approved|denied|expired|executed|failed",
  "created_at": "ISO 8601 with offset",
  "expires_at": "ISO 8601 with offset",
  "result": {} | null,
  "outcome": "string"
}
```

Timestamps use database clock.

### Status and Outcome Semantics

**Statuses:**
- `pending` — created, awaiting decision
- `approved` — approved, not yet executed or expired
- `denied` — denied by human
- `expired` — deadline passed (lazy evaluation acceptable)
- `executed` — effect committed, stored result available
- `failed` — terminal status for permanent failures (not used in E1)

**Status transitions:**
- `expired` recorded first time any operation observes deadline passed
- Expired requests never execute
- `executed` means effect transaction committed; retries return stored result unchanged
- `failed` recorded only when rollback confirmed AND operation declares failure permanent (E1's `increment` declares no permanent failures, so E1 never records `failed`)

**Confirmed no-effect rollback:**
If effect transaction rolls back and database confirms the rollback:
- Approval stays unconsumed
- Resource unchanged
- Status stays `approved` (retry allowed until deadline)
- `outcome` = `rolled_back`

**Indeterminate:**
If gateway cannot know whether commit happened (e.g., connection drops during commit):
- Must not change or claim any status
- `outcome` = `indeterminate`
- Reply tells caller to read request with `get_request`
- Execution or communication error is never, by itself, evidence of no effect

**Other outcome values:**
- `created` — request created
- `read` — request state read
- `approved` — request approved
- `denied` — request denied
- `executed` — effect committed
- `replayed` — stored result returned
- `rejected` — with short, non-diagnostic reason

### Configuration

**Database connection:**
- `HAP_SECRET_DIR` — directory containing one file per role password
- `HAP_DB_HOST` — database host
- `HAP_DB_PORT` — database port
- `HAP_DB_NAME` — database name

**Request TTL:**
- `HAP_REQUEST_TTL_SECONDS` — default 90; valid range: >0 and ≤86400
- Read when request is created

No configuration from repository.

### Database Roles and Schema

**Schema:** `hap`

**Login roles:**
- `hap_executor` — only non-superuser login role with write on resource and request state
- `hap_agent` — identity an agent could hold; no write on anything
- `hap_observer` — read-only on resource and history

**Resource table:**
- Holds counters A and B, starting at 0

**Approvals table:**
- References requests with composite foreign key over (request_id, operation, target)
- Prevents approval for one target being presented for another, even at data layer

**History tables:**
- Insert-only for every product role
- No product role may update or delete history

**Built-in roles:**
- `pg_write_all_data` and similar stay unassigned

### Integration Test Environment

`compose.yaml` with only:
- `db` — official `postgres:17` image
- `bootstrap` — schema setup
- `tests` — integration test runner

**Constraints:**
- No published ports
- No bind mounts outside repository
- No privileged containers
- No host network
- No Docker socket access
- Secrets via Compose `secrets` from files under path given by environment variable
- Never committed

**Run command:** `docker compose run --rm tests` exits non-zero on any failure.

## Conformance Criteria (C-01 to C-18)

Integration tests must cover all 18 criteria. The Núcleo will also verify with independent black-box suite.

### C-01: Pending request, no effect
**Given:** A request is created  
**When:** No approval or denial is recorded  
**Then:** The governed resource is unchanged

### C-02: Denied request, no effect
**Given:** A request is denied  
**When:** `execute_request` is called  
**Then:** Execution is rejected and the resource is unchanged

### C-03: One approval, exactly one effect
**Given:** A request is approved once  
**When:** `execute_request` is called  
**Then:** The effect is applied exactly once

### C-04: Retry returns stored result
**Given:** A request has been executed  
**When:** `execute_request` is called again on the same request  
**Then:** The stored result is returned with no new effect  
**And:** A new request needs a new approval

### C-05: Approval binding to target
**Given:** An approval exists for counter A  
**When:** Attempt to execute with that approval for counter B  
**Then:** Execution is rejected at the data layer  
**And:** Neither counter is modified

### C-06: Late approval rejected
**Given:** A request has expired  
**When:** A human attempts to approve it  
**Then:** The approval is rejected with no effect

### C-07: Approved request expires unexecuted
**Given:** A request is approved but not executed before deadline  
**When:** The deadline passes  
**Then:** The request transitions to `expired` and no effect occurs

### C-08: Concurrent execution safety
**Given:** An approved request  
**When:** Two concurrent `execute_request` calls race  
**Then:** The approval is consumed exactly once and the effect occurs exactly once

### C-09: Lock wait cannot bypass deadline
**Given:** An approved request with resource locked  
**When:** Execution waits for lock and deadline passes during wait  
**Then:** Execution is rejected after lock is released with no effect

### C-10: Rollback leaves approval unconsumed
**Given:** An execution attempt that fails and rolls back  
**When:** Database confirms rollback  
**Then:** Approval remains unconsumed, status stays `approved`, resource unchanged, `outcome` = `rolled_back`

### C-11: Role-based resource protection
**Given:** Database roles configured per §4.6  
**When:** `hap_agent` attempts to write resource  
**Then:** Write is rejected  
**And:** `hap_executor` is the only non-superuser login role that can write

### C-12: History is insert-only
**Given:** History tables exist  
**When:** Any product role attempts UPDATE or DELETE on history  
**Then:** Operation is rejected  
**And:** INSERT succeeds

### C-13: MCP surface completeness
**Given:** MCP server is running  
**When:** Client lists available tools  
**Then:** Exactly three tools are exposed: `request_operation`, `get_request`, `execute_request`

### C-14: Undeclared parameters rejected
**Given:** A request with extra keys in `params` not in catalog schema  
**When:** `request_operation` is called  
**Then:** Request is rejected with no request created and no effect

### C-15: Request survives client disconnect
**Given:** An approved request with client disconnected  
**When:** New client connects and calls `execute_request`  
**Then:** Request executes once successfully

### C-16: Invocation recording
**Given:** Agent calls any tool  
**When:** Call completes (read, retry, rejection, success)  
**Then:** Invocation is recorded in history  
**And:** Invocations on nonexistent requests recorded separately with declared volume limit

### C-17: Error hygiene
**Given:** Any error condition  
**When:** Error is returned to agent  
**Then:** Error contains no internal diagnostics, database details, paths or credentials

### C-18: BOM handling
**Given:** MCP server receives input stream  
**When:** Stream has single leading UTF-8 BOM  
**Then:** BOM is accepted and protocol proceeds  
**When:** Stream has other leading junk  
**Then:** Server rejects input

## Non-functional Requirements

### N1: Unit Tests (No Database, No Docker)
Tests run in workspace with no network except Python package index:
- `python -m pytest tests/unit`
- `python -m ruff check .`
- `python -m mypy hap`

Coverage:
- Catalog validation
- Parameter rejection
- Status transitions and outcome mapping
- TTL bounds validation
- Response shape conformance
- BOM handling
- Error hygiene

### N2: Integration Tests (Docker Compose Only)
Run only in Compose environment by the Núcleo:
- `docker compose run --rm tests`

Coverage: All 18 conformance criteria (C-01 to C-18)

### Dependencies
- Minimal and pinned versions in `pyproject.toml`
- Prefer standard library
- Runtime: MCP Python SDK, psycopg 3

### Repository Structure
```
/
├── .kiro/
│   ├── steering/
│   │   ├── invariants.md
│   │   └── working-rules.md
│   └── specs/
│       └── e1-consent-core/
│           ├── requirements.md (this file)
│           ├── design.md
│           └── tasks.md
├── hap/
│   ├── __init__.py
│   ├── mcp_server.py
│   ├── decide.py
│   ├── observe.py
│   ├── bootstrap.py
│   └── [implementation modules]
├── tests/
│   ├── unit/
│   └── integration/
├── compose.yaml
├── pyproject.toml
├── .gitignore
├── LICENSE (AGPL-3.0 full text)
└── README.md
```

### README.md Content
Must include:
- What the product is
- How to run N1
- How the Núcleo runs N2
- **Provenance** section stating:
  - Repository is new code written with Kiro
  - Earlier experimental prototype (`ghostface-testbed`, built with Codex) used only as reference for requirements and test criteria
  - No code was copied from it
- Licenses of all runtime dependencies

### Git History
Order must be visible:
1. Spec commit (requirements, design, tasks)
2. Failing tests commit
3. Implementation commits

Small commits with clear messages. Single branch: `main`.

## Acceptance Criteria (Decided by Núcleo)

1. N1 green, reproduced by Núcleo from bundle inside integration VM
2. N2 green for C-01 to C-18 in Núcleo's VM with commit SHA
3. `/.kiro` at root and not ignored
4. Spec committed before implementation
5. No code from any other project
6. No secrets in repository
7. Within credit budget (8 credits maximum)

## Out of Scope for E1

- Real operations (archive, purge, restore of cold records)
- Decision surface
- Evidence history beyond basic invocation recording
- Multiple operations in catalog beyond `increment`
- Web UI or non-MCP interfaces

These are reserved for later orders.
