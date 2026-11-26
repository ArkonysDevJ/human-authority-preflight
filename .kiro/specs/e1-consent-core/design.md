# E1 Design: Consent Gateway Core (P1)

**Work Order:** GF-01-E1  
**Date:** 25/11/2026

## Architecture Overview

The consent gateway enforces human-authority preflight for AI agents through three isolated processes:

1. **MCP Server** (`hap.mcp_server`) — Agent-facing interface (read-only on approvals)
2. **Decision CLI** (`hap.decide`) — Human-facing interface (write on approvals, never exposed to agents)
3. **Observer** (`hap.observe`) — Read-only monitoring interface

All state lives in PostgreSQL with role-based access control enforcing invariants at the data layer.

## Database Schema

### Schema: `hap`

All tables and objects live in the `hap` schema.

### Roles

| Role | Purpose | Grants |
|------|---------|--------|
| `hap_executor` | Gateway execution engine | READ/WRITE on requests, approvals, resource; INSERT on history; USAGE on sequences |
| `hap_agent` | Agent-reachable identity | SELECT on requests and history only; no write anywhere |
| `hap_observer` | Read-only monitoring | SELECT on resource and history only |

**Security model:**
- Only `hap_executor` can write the resource (counters)
- Only `hap_executor` can write requests and approvals
- Agents (MCP server when using `hap_agent` role) can only read requests
- History tables are INSERT-only for all product roles via trigger-enforced constraints

### Table: `resource`

Holds the governed resource (synthetic counters for E1).

```sql
CREATE TABLE hap.resource (
    counter_name TEXT PRIMARY KEY CHECK (counter_name IN ('A', 'B')),
    counter_value BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Initial data
INSERT INTO hap.resource (counter_name) VALUES ('A'), ('B');
```

**Grants:** Only `hap_executor` has UPDATE/SELECT. `hap_observer` has SELECT only.

### Table: `requests`

Tracks all operation requests.

```sql
CREATE TABLE hap.requests (
    request_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    operation TEXT NOT NULL,
    params JSONB NOT NULL,
    target TEXT NOT NULL, -- Extracted from params for FK (e.g., counter name)
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'denied', 'expired', 'executed', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    result JSONB,
    outcome TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_requests_status ON hap.requests(status);
CREATE INDEX idx_requests_expires_at ON hap.requests(expires_at) WHERE status IN ('pending', 'approved');
```

**Grants:**
- `hap_executor`: SELECT, INSERT, UPDATE
- `hap_agent`: SELECT only
- `hap_observer`: SELECT only

### Table: `approvals`

Records human decisions. Composite FK binds approval to exact request+operation+target.

```sql
CREATE TABLE hap.approvals (
    approval_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL,
    operation TEXT NOT NULL,
    target TEXT NOT NULL,
    approved BOOLEAN NOT NULL,
    decided_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    consumed BOOLEAN NOT NULL DEFAULT FALSE,
    consumed_at TIMESTAMPTZ,
    FOREIGN KEY (request_id, operation, target) 
        REFERENCES hap.requests(request_id, operation, target)
);

CREATE UNIQUE INDEX idx_approvals_request_unconsumed 
    ON hap.approvals(request_id) 
    WHERE NOT consumed;

CREATE INDEX idx_approvals_consumed ON hap.approvals(consumed) WHERE NOT consumed;
```

**Composite FK enforces GF-INV-03:** An approval for one target cannot be used for another, even at data layer.

**Grants:**
- `hap_executor`: SELECT, INSERT, UPDATE
- No other role has access

### Table: `invocation_history`

Records all agent invocations on existing requests.

```sql
CREATE TABLE hap.invocation_history (
    history_id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES hap.requests(request_id),
    operation TEXT NOT NULL,
    invoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    outcome TEXT NOT NULL,
    client_info JSONB
);

CREATE INDEX idx_invocation_history_request ON hap.invocation_history(request_id);
CREATE INDEX idx_invocation_history_invoked_at ON hap.invocation_history(invoked_at);
```

**Insert-only enforcement:** Trigger blocks UPDATE/DELETE for all product roles.

**Grants:**
- `hap_executor`: INSERT, SELECT
- `hap_agent`: SELECT only
- `hap_observer`: SELECT only

### Table: `orphan_invocations`

Records invocations on nonexistent requests, with volume limit.

```sql
CREATE TABLE hap.orphan_invocations (
    invocation_id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL,
    operation TEXT NOT NULL,
    invoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    outcome TEXT NOT NULL
);

CREATE INDEX idx_orphan_invocations_invoked_at ON hap.orphan_invocations(invoked_at);
```

**Volume limit:** Trigger enforces max 10,000 rows; oldest entries deleted when limit reached.

**Insert-only enforcement:** Same trigger pattern as `invocation_history`.

**Grants:**
- `hap_executor`: INSERT, SELECT, DELETE (for volume management)
- `hap_agent`: SELECT only
- `hap_observer`: SELECT only

### Triggers

#### Insert-only enforcement

```sql
CREATE TRIGGER prevent_history_modifications
    BEFORE UPDATE OR DELETE ON hap.invocation_history
    FOR EACH ROW EXECUTE FUNCTION hap.prevent_modifications();

CREATE TRIGGER prevent_orphan_modifications
    BEFORE UPDATE OR DELETE ON hap.orphan_invocations
    FOR EACH ROW EXECUTE FUNCTION hap.prevent_modifications();
```

Function `prevent_modifications()` raises exception for all product roles except during volume management operations.

#### Orphan volume management

```sql
CREATE TRIGGER enforce_orphan_volume
    AFTER INSERT ON hap.orphan_invocations
    FOR EACH STATEMENT EXECUTE FUNCTION hap.enforce_orphan_volume_limit();
```

Keeps table at ≤10,000 rows by deleting oldest entries.

## Operation Catalog

E1 supports one operation: `increment`.

**Catalog entry:**
```python
CATALOG = {
    "increment": {
        "params_schema": {
            "type": "object",
            "properties": {
                "counter": {"type": "string", "enum": ["A", "B"]}
            },
            "required": ["counter"],
            "additionalProperties": False
        },
        "permanent_failures": []  # Empty list = no failures are permanent
    }
}
```

**Validation:**
- Unknown operation → reject with `rejected` outcome, no request created
- Invalid params → reject with `rejected` outcome, no request created
- Extra keys in params → reject (enforced by `additionalProperties: false`)

**Target extraction:**
- For `increment`: target = `params["counter"]`

## MCP Server (`hap.mcp_server`)

### Entry Point

`python -m hap.mcp_server` runs MCP server over stdio.

**BOM handling (§4.1, C-18):**
- Accept single leading UTF-8 BOM (bytes `EF BB BF`)
- Reject any other leading junk before JSON-RPC messages
- Windows PowerShell 5.1 compatibility requirement

### Connection Configuration

Connects to database as `hap_agent` role (read-only on requests and history).

**Configuration sources:**
- `HAP_DB_HOST`, `HAP_DB_PORT`, `HAP_DB_NAME`
- `HAP_SECRET_DIR` → read password from `hap_agent.txt`

### Tool Implementations

#### `request_operation`

**Input schema:**
```json
{
  "type": "object",
  "properties": {
    "operation": {"type": "string"},
    "params": {"type": "object"}
  },
  "required": ["operation", "params"],
  "additionalProperties": false
}
```

**Flow:**
1. Validate operation exists in catalog → reject if unknown
2. Validate params against catalog schema (including `additionalProperties: false`) → reject if invalid
3. Extract target from params
4. Read `HAP_REQUEST_TTL_SECONDS` (default 90, range >0 and ≤86400)
5. Calculate `expires_at = NOW() + TTL`
6. INSERT request as `pending` with `outcome = 'created'`
7. INSERT invocation to `invocation_history`
8. Return response object

**Database role:** Connects as `hap_executor` for this operation (needs INSERT on requests).

**Error handling (GF-INV-10):**
- Return generic errors to agent: `"rejected": "invalid operation"`, `"rejected": "invalid parameters"`
- Log detailed errors internally
- Never expose SQL errors, schema details or paths

#### `get_request`

**Input schema:**
```json
{
  "type": "object",
  "properties": {
    "request_id": {"type": "string", "format": "uuid"}
  },
  "required": ["request_id"],
  "additionalProperties": false
}
```

**Flow:**
1. Parse UUID → reject if invalid
2. SELECT request by ID as `hap_agent` role
3. If not found → record to `orphan_invocations`, return `"rejected": "request not found"`
4. Check expiry: if `NOW() > expires_at` and status not terminal → UPDATE status to `expired` (needs `hap_executor`)
5. INSERT invocation to `invocation_history` with `outcome = 'read'`
6. Return response object

**Database roles:**
- Read as `hap_agent`
- Expiry check and history insert as `hap_executor`

#### `execute_request`

**Input schema:**
```json
{
  "type": "object",
  "properties": {
    "request_id": {"type": "string", "format": "uuid"}
  },
  "required": ["request_id"],
  "additionalProperties": false
}
```

**Flow:**
1. Parse UUID → reject if invalid
2. BEGIN TRANSACTION (SERIALIZABLE isolation) as `hap_executor`
3. SELECT request FOR UPDATE NOWAIT
   - If not found → record to `orphan_invocations`, return rejection
   - If locked → fail fast, let caller retry
4. Check status:
   - If `executed` → INSERT history with `outcome = 'replayed'`, return stored result
   - If `denied`, `expired`, `failed` → INSERT history with `outcome = 'rejected'`, return rejection
   - If not `approved` → INSERT history with `outcome = 'rejected'`, return rejection
5. Check deadline WITH database clock AFTER acquiring locks (GF-INV-05):
   - `SELECT NOW() > expires_at` → UPDATE status to `expired`, INSERT history, ROLLBACK, return rejection
6. SELECT approval FOR UPDATE:
   - Composite FK (request_id, operation, target) enforces binding (GF-INV-03)
   - If not found or already consumed → INSERT history, ROLLBACK, return rejection
7. Lock resource: SELECT counter FOR UPDATE (blocks concurrent executions)
8. Apply effect: UPDATE resource SET counter_value = counter_value + 1
9. Mark approval consumed: UPDATE approvals SET consumed = TRUE, consumed_at = NOW()
10. Store result: UPDATE requests SET status = 'executed', result = {new_value}, outcome = 'executed'
11. INSERT invocation history with `outcome = 'executed'`
12. COMMIT
13. Return response object

**Rollback handling (GF-INV-04, C-10):**
- Application-level errors → explicit ROLLBACK
- Database confirms rollback → approval unconsumed, status stays `approved`, `outcome = 'rolled_back'`
- Connection drop during COMMIT → cannot determine state
  - Do not update status
  - Return `outcome = 'indeterminate'`
  - Tell caller to use `get_request` to check actual state

**Concurrency (C-08):**
- `SELECT FOR UPDATE NOWAIT` on request
- `SELECT FOR UPDATE` on approval (implicit with composite FK check)
- `SELECT FOR UPDATE` on resource
- SERIALIZABLE isolation
- Second execution waits on lock, then finds approval already consumed

**Lock wait vs deadline (C-09):**
- Use `NOWAIT` on request lock to fail fast
- Deadline checked AFTER acquiring lock with database clock
- If deadline passed during wait → reject after lock acquired

## Decision CLI (`hap.decide`)

### Entry Points

**Approval:**
```
python -m hap.decide approve <request_id>
```

**Denial:**
```
python -m hap.decide deny <request_id>
```

Both print one JSON object (response shape from §4.3).

### Connection Configuration

Connects as `hap_executor` role (needs write on approvals and requests).

**Configuration sources:** Same as MCP server.

### Flow

1. Parse request_id as UUID → exit with error if invalid
2. BEGIN TRANSACTION
3. SELECT request FOR UPDATE
   - If not found → exit with error
4. Check status:
   - If `expired` → reject approval/denial (C-06)
   - If `executed`, `denied`, `failed` → reject (already terminal)
5. Check expiry with database clock:
   - `SELECT NOW() > expires_at` → UPDATE status to `expired`, reject operation
6. INSERT approval record (approved = true/false, consumed = false)
7. UPDATE request status to `approved` or `denied`, outcome = same
8. COMMIT
9. Print JSON response

**Error handling:**
- Human-facing errors can be more detailed than agent errors
- Still no credentials or internal paths

## Observer (`hap.observe`)

### Entry Points

**Single read:**
```
python -m hap.observe
```

**Watch mode:**
```
python -m hap.observe --watch
```

### Connection Configuration

Connects as `hap_observer` role (read-only on resource and history).

### Output Format

```json
{
  "counters": {
    "A": 0,
    "B": 0
  },
  "timestamp": "2026-11-25T22:50:00+00:00"
}
```

Watch mode repeats every second.

## Bootstrap (`hap.bootstrap`)

### Entry Point

```
python -m hap.bootstrap
```

### Connection Configuration

Connects as a database superuser or admin role (not a product role).

**Configuration sources:**
- `HAP_DB_HOST`, `HAP_DB_PORT`, `HAP_DB_NAME`
- `HAP_SECRET_DIR` → read admin password from `postgres.txt` or `admin.txt`
- Requires `HAP_EXECUTOR_PASSWORD`, `HAP_AGENT_PASSWORD`, `HAP_OBSERVER_PASSWORD` env vars or files

### Operations (Idempotent)

1. Create schema `hap` if not exists
2. Create roles if not exist:
   - `hap_executor` with password
   - `hap_agent` with password
   - `hap_observer` with password
3. Create tables: `resource`, `requests`, `approvals`, `invocation_history`, `orphan_invocations`
4. Create functions: `prevent_modifications()`, `enforce_orphan_volume_limit()`
5. Create triggers
6. Create indexes
7. Grant permissions per role definitions
8. Insert initial resource data if not exists
9. Add composite unique constraint on requests(request_id, operation, target) for FK

**Idempotency:** Use `IF NOT EXISTS` and conditional inserts.

**Error handling:** Exit non-zero if bootstrap fails.

## Module Structure

```
hap/
├── __init__.py
├── catalog.py          # Operation catalog definitions
├── config.py           # Configuration loading (env vars, secret files)
├── db.py               # Database connection management, role-specific pools
├── models.py           # Request/response data models, status enums
├── validation.py       # Parameter validation against catalog schemas
├── errors.py           # Custom exceptions, error sanitization
├── mcp_server.py       # MCP server implementation
│   ├── __main__.py
│   ├── bom.py          # BOM detection and stripping
│   └── tools.py        # Tool implementations
├── decide.py           # Decision CLI
│   └── __main__.py
├── observe.py          # Observer CLI
│   └── __main__.py
├── bootstrap.py        # Schema bootstrap
│   └── __main__.py
└── executor.py         # Core execution logic, transaction management
```

## Error Handling and Logging

### Agent-facing Errors (GF-INV-10)

**Sanitized error responses:**
```json
{
  "request_id": "...",
  "outcome": "rejected",
  "reason": "invalid operation"
}
```

**Generic reasons:**
- `"invalid operation"`
- `"invalid parameters"`
- `"request not found"`
- `"not approved"`
- `"expired"`
- `"denied"`

Never expose:
- SQL errors or constraint names
- File paths
- Connection strings
- Internal stack traces
- Database schema details

### Logging

**Stdout/stderr separation:**
- MCP server: protocol messages on stdout only
- Logging: stderr for all processes
- Observer: JSON on stdout, errors on stderr

**Log levels:**
- DEBUG: SQL queries, transaction boundaries
- INFO: Request lifecycle events
- WARNING: Rejections, expiries
- ERROR: Database errors, connection failures

**Production consideration:** Log aggregation captures stderr.

## Transaction Isolation

**Execution transactions:** SERIALIZABLE isolation
- Prevents phantom reads
- Ensures deadline check with database clock is consistent
- Prevents race conditions on approval consumption

**Other operations:** READ COMMITTED (default) sufficient

## Configuration Validation

**On startup:**
- Required env vars present
- Secret files exist and readable
- TTL range valid (>0, ≤86400)
- Database reachable

**Missing configuration:** Fail fast with clear error (not logged to agent-facing output).

## Testing Strategy

### Unit Tests (N1)

**No database required:**
- Catalog validation logic
- Parameter schema matching
- Status transition rules
- Outcome mapping
- TTL bounds validation
- Response shape construction
- BOM detection and stripping
- Error sanitization

**Mocked database:** Use pytest fixtures with mock connections.

### Integration Tests (N2)

**Full stack with PostgreSQL:**
- All 18 conformance criteria (C-01 to C-18)
- Run in Docker Compose only
- Each test:
  1. Bootstrap clean database
  2. Execute scenario
  3. Assert database state and response
  4. Verify invariants

**Concurrency tests (C-08, C-09):**
- Use threading or multiprocessing
- Simulate lock contention
- Verify exactly-once semantics

## Security Properties

| Invariant | Enforcement Mechanism |
|-----------|----------------------|
| GF-INV-01 | Only `hap_executor` has write grants; agents connect as `hap_agent` |
| GF-INV-02 | Execution checks approval exists and unconsumed in transaction |
| GF-INV-03 | Composite FK on (request_id, operation, target) in approvals table |
| GF-INV-04 | Approval consumed in same transaction as effect; retries check `executed` status |
| GF-INV-05 | Deadline checked with `SELECT NOW()` after locks acquired |
| GF-INV-06 | MCP tools hardcoded; no SQL passthrough; catalog validates operations |
| GF-INV-07 | All tools insert to history; orphan invocations separate with volume limit |
| GF-INV-08 | No code checks agent identity or instructions |
| GF-INV-09 | No code trusts agent-provided status or outcome |
| GF-INV-10 | Error sanitization layer between exceptions and agent responses |

## Open Questions for Núcleo Review

1. **Composite FK on requests:** Requires unique constraint on (request_id, operation, target). Since request_id is already unique (PK), this means adding operation and target to that unique constraint. Should requests table have a composite PK, or add a separate unique constraint?

2. **Executor role for request creation:** Work order states `hap_agent` has no write anywhere, but `request_operation` must INSERT requests. Design assumes MCP server switches to `hap_executor` context for writes. Confirm this is acceptable, or should there be a separate `hap_requestor` role?

3. **Bootstrap authentication:** Bootstrap needs superuser or owner privileges to create roles and grants. Should bootstrap connect as `postgres` user, or expect a dedicated admin role?

4. **Indeterminate outcome handling:** When connection drops during COMMIT and state is unknown, design returns `outcome = 'indeterminate'` without changing request status. Should there be a separate `indeterminate` status, or is leaving status as `approved` correct?

5. **Volume limit for orphan_invocations:** Design specifies 10,000 rows. Should this be configurable, or is 10k acceptable as a constant?

These questions do not block implementation; design proceeds with stated assumptions and Núcleo can adjust during review.
