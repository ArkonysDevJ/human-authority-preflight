# E1 Tasks: Consent Gateway Core (P1)

**Work Order:** GF-01-E1  
**Date:** 25/11/2026

## Task Breakdown

Tasks follow the mandated order: spec → tests → implementation.

### Phase 1: Specification ✓

- [x] T001: Create `.kiro` directory structure
- [x] T002: Write `steering/invariants.md`
- [x] T003: Write `steering/working-rules.md`
- [x] T004: Write `specs/e1-consent-core/requirements.md`
- [x] T005: Write `specs/e1-consent-core/design.md`
- [x] T006: Write `specs/e1-consent-core/tasks.md` (this file)
- [ ] T007: Commit spec to Git

### Phase 2: Repository Skeleton

- [ ] T008: Initialize Git repository with `main` branch
- [ ] T009: Create `.gitignore` (never exclude `/.kiro`)
- [ ] T010: Copy AGPL-3.0 LICENSE full text to `/LICENSE`
- [ ] T011: Create `pyproject.toml` with pinned dependencies
- [ ] T012: Create basic `README.md` structure
- [ ] T013: Commit skeleton

### Phase 3: Package Structure

- [ ] T014: Create `hap/__init__.py`
- [ ] T015: Create `hap/models.py` (status enums, data models)
- [ ] T016: Create `hap/catalog.py` (operation catalog)
- [ ] T017: Create `hap/errors.py` (custom exceptions)
- [ ] T018: Create `hap/config.py` (configuration loading)
- [ ] T019: Commit package structure

### Phase 4: Unit Tests (Failing)

#### Catalog and Validation Tests
- [ ] T020: `tests/unit/test_catalog.py`
  - Test operation lookup (known/unknown)
  - Test catalog schema structure
  - Test permanent failure declarations

- [ ] T021: `tests/unit/test_validation.py`
  - Test valid params for `increment` operation
  - Test invalid counter value (not A or B)
  - Test extra keys rejected (`additionalProperties: false`)
  - Test missing required keys
  - Test wrong type for counter

#### Status and Outcome Tests
- [ ] T022: `tests/unit/test_models.py`
  - Test status enum values
  - Test valid status transitions
  - Test invalid status transitions
  - Test outcome mapping for each status
  - Test response shape construction
  - Test all required fields present

#### TTL Tests
- [ ] T023: `tests/unit/test_config.py`
  - Test default TTL (90 seconds)
  - Test TTL range validation (>0, ≤86400)
  - Test TTL out of range rejected
  - Test TTL from environment variable

#### BOM Handling Tests
- [ ] T024: `tests/unit/test_bom.py`
  - Test single UTF-8 BOM accepted (EF BB BF)
  - Test no BOM accepted
  - Test double BOM rejected
  - Test other leading junk rejected
  - Test BOM stripping preserves rest of stream

#### Error Sanitization Tests
- [ ] T025: `tests/unit/test_errors.py`
  - Test SQL error sanitized (no constraint names)
  - Test path not in error message
  - Test connection string not in error message
  - Test generic rejection reasons only
  - Test stack trace not exposed

- [ ] T026: Commit failing unit tests

### Phase 5: Implementation (Core Modules)

#### Configuration
- [ ] T027: Implement `hap/config.py`
  - Load env vars (HAP_DB_*, HAP_SECRET_DIR, HAP_REQUEST_TTL_SECONDS)
  - Read password files from secret directory
  - Validate TTL range
  - Fail fast on missing config

#### Models
- [ ] T028: Implement `hap/models.py`
  - Status enum
  - Outcome enum
  - Request data model
  - Response data model
  - Response shape construction

#### Catalog
- [ ] T029: Implement `hap/catalog.py`
  - Define increment operation schema
  - Operation lookup function
  - Target extraction function

#### Validation
- [ ] T030: Implement `hap/validation.py`
  - Validate operation against catalog
  - Validate params against JSON schema
  - Enforce `additionalProperties: false`

#### Error Handling
- [ ] T031: Implement `hap/errors.py`
  - Custom exception classes
  - Error sanitization function
  - Generic error response builder

#### BOM Handling
- [ ] T032: Implement `hap/mcp_server/bom.py`
  - Detect UTF-8 BOM
  - Strip single BOM
  - Reject invalid input

- [ ] T033: Commit core modules
- [ ] T034: Run unit tests (should pass)
- [ ] T035: Run ruff and mypy (should pass)

### Phase 6: Database Layer

- [ ] T036: Implement `hap/db.py`
  - Connection pool management
  - Role-specific connection functions
  - Transaction context managers
  - Reconnection logic

- [ ] T037: Implement `hap/bootstrap.py` module
  - Schema creation
  - Role creation with passwords
  - Table creation (resource, requests, approvals, histories)
  - Function creation (triggers)
  - Trigger creation
  - Index creation
  - Grant statements
  - Initial data insert
  - Idempotency for all operations

- [ ] T038: Implement `hap/bootstrap/__main__.py` entry point

- [ ] T039: Commit database layer

### Phase 7: Observer CLI

- [ ] T040: Implement `hap/observe.py`
  - Connect as `hap_observer`
  - Query counter values
  - Format JSON output
  - Single read mode
  - Watch mode (loop every second)

- [ ] T041: Implement `hap/observe/__main__.py` entry point

- [ ] T042: Commit observer

### Phase 8: Decision CLI

- [ ] T043: Implement `hap/decide.py`
  - Connect as `hap_executor`
  - Parse request_id argument
  - Approve subcommand
  - Deny subcommand
  - Transaction logic
  - Expiry check before decision
  - Response formatting

- [ ] T044: Implement `hap/decide/__main__.py` entry point

- [ ] T045: Commit decision CLI

### Phase 9: Executor Logic

- [ ] T046: Implement `hap/executor.py`
  - Request creation logic
  - Request retrieval with expiry check
  - Execution transaction:
    - Lock acquisition (FOR UPDATE NOWAIT)
    - Status checks
    - Deadline check after lock
    - Approval consumption check (composite FK)
    - Resource lock and update
    - Result storage
    - History recording
  - Rollback detection
  - Indeterminate state handling
  - Idempotent retry logic

- [ ] T047: Commit executor logic

### Phase 10: MCP Server

- [ ] T048: Implement `hap/mcp_server/tools.py`
  - Tool: request_operation (input schema, validation, execution)
  - Tool: get_request (input schema, execution)
  - Tool: execute_request (input schema, execution via executor)
  - History recording for all tools
  - Orphan invocation recording

- [ ] T049: Implement `hap/mcp_server.py`
  - MCP server setup
  - Tool registration (exactly 3 tools)
  - BOM handling on stdin
  - Stdio transport
  - Protocol message routing

- [ ] T050: Implement `hap/mcp_server/__main__.py` entry point

- [ ] T051: Commit MCP server

- [ ] T052: Run all unit tests
- [ ] T053: Run ruff check
- [ ] T054: Run mypy

### Phase 11: Integration Tests (Docker Compose)

#### Compose Configuration
- [ ] T055: Create `compose.yaml`
  - Service: db (postgres:17)
  - Service: bootstrap (runs hap.bootstrap)
  - Service: tests (runs pytest integration suite)
  - Secrets configuration
  - Network isolation
  - No published ports
  - No privileged containers

#### Test Fixtures
- [ ] T056: `tests/integration/conftest.py`
  - Database connection fixture
  - Bootstrap fixture (clean DB for each test)
  - MCP client fixture
  - Helper functions for common operations

#### Conformance Tests (C-01 to C-18)
- [ ] T057: `tests/integration/test_conformance_basic.py`
  - C-01: Pending request, no effect
  - C-02: Denied request, no effect
  - C-03: One approval, exactly one effect

- [ ] T058: `tests/integration/test_conformance_replay.py`
  - C-04: Retry returns stored result

- [ ] T059: `tests/integration/test_conformance_binding.py`
  - C-05: Approval binding to target (data layer test)

- [ ] T060: `tests/integration/test_conformance_expiry.py`
  - C-06: Late approval rejected
  - C-07: Approved request expires unexecuted

- [ ] T061: `tests/integration/test_conformance_concurrency.py`
  - C-08: Concurrent execution safety
  - C-09: Lock wait cannot bypass deadline

- [ ] T062: `tests/integration/test_conformance_rollback.py`
  - C-10: Rollback leaves approval unconsumed

- [ ] T063: `tests/integration/test_conformance_security.py`
  - C-11: Role-based resource protection
  - C-12: History is insert-only

- [ ] T064: `tests/integration/test_conformance_mcp.py`
  - C-13: MCP surface completeness
  - C-14: Undeclared parameters rejected
  - C-15: Request survives client disconnect

- [ ] T065: `tests/integration/test_conformance_history.py`
  - C-16: Invocation recording

- [ ] T066: `tests/integration/test_conformance_errors.py`
  - C-17: Error hygiene

- [ ] T067: `tests/integration/test_conformance_bom.py`
  - C-18: BOM handling

- [ ] T068: Commit integration tests

### Phase 12: Documentation

- [ ] T069: Complete `README.md`
  - What Ghostface is
  - How to run N1 tests
  - How Núcleo runs N2 tests
  - Provenance section (new code, Kiro-built, ghostface-testbed only for reference)
  - Runtime dependency licenses

- [ ] T070: Review all docstrings in code

- [ ] T071: Commit documentation

### Phase 13: Final Verification (N1 Only)

- [ ] T072: Run `python -m pytest tests/unit` → capture output
- [ ] T073: Run `python -m ruff check .` → capture output
- [ ] T074: Run `python -m mypy hap` → capture output
- [ ] T075: Verify `.kiro` not in `.gitignore`
- [ ] T076: Verify Git history shows spec → tests → implementation order
- [ ] T077: Verify no secrets in repository
- [ ] T078: Verify no code reused from other projects

### Phase 14: Delivery

- [ ] T079: Create git bundle: `git bundle create hap-e1-<timestamp>.bundle --all`
- [ ] T080: Create N1 output file with commit SHA and test results
- [ ] T081: Create report file with:
  - What was built and where
  - N1 results (numbers)
  - Which criteria have integration tests (C-01 to C-18)
  - Open questions from design doc
  - Any blockers encountered

- [ ] T082: Copy all three files to `C:\ProgramData\HapOutbox`

## Estimated Complexity

**High complexity tasks:**
- T046: Executor logic (transaction management, rollback detection, indeterminate handling)
- T048: MCP tool implementations (integration with executor, history recording)
- T061: Concurrency tests (threading, lock contention simulation)

**Medium complexity tasks:**
- T037: Bootstrap (schema creation, grants, idempotency)
- T043: Decision CLI (transaction logic, expiry checks)
- T049: MCP server (stdio protocol, BOM handling)

**Low complexity tasks:**
- T020-T025: Unit tests (pure logic, no external dependencies)
- T027-T032: Core modules (data structures, validation)
- T040: Observer (read-only queries)

## Dependencies

```
T001-T006 (spec) → T007 (commit spec) → all other phases
T008-T013 (skeleton) → T014-T019 (package structure)
T020-T026 (failing tests) → T027-T035 (core implementation to make tests pass)
T036 (db layer) → T037-T039 (bootstrap), T040-T042 (observer), T043-T045 (decide), T046-T047 (executor)
T046 (executor) → T048-T051 (MCP server uses executor)
T055-T056 (compose + fixtures) → T057-T067 (integration tests)
All implementation → T069-T071 (documentation)
Everything → T072-T078 (verification) → T079-T082 (delivery)
```

## Checkpoint Plan (§9)

At 4 credits used (Núcleo notifies):
1. Stop at next safe commit point
2. Write checkpoint report to outbox:
   - Progress: completed tasks
   - Criteria satisfied: which C-01 to C-18 have tests
   - Pending items: remaining tasks
   - Blockers: any `[BLOCKED]` items
   - Plan changes: anything to adjust
3. Wait for Núcleo approval to continue
4. Resume only after Núcleo says so

Do not exceed 8 credits total for E1.

## Notes

- Each commit should be small and focused on one task or small group of related tasks
- Commit messages should reference task IDs (e.g., "T027: Implement configuration loading")
- If a task is blocked, stop and report immediately
- Integration tests (T055-T068) are written but not executed by builder (no Docker)
- N2 execution is Núcleo's responsibility in their VM
