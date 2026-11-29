# E1-P3 Design

## Creation
One statement, so both timestamps come from one instant:
`WITH t AS (SELECT clock_timestamp() AS ts) INSERT INTO hap.requests (...) SELECT ..., t.ts, t.ts + (%s::int * INTERVAL '1 second'), ... FROM t RETURNING created_at, expires_at`.
The reply is built from the returned row.

## Execution order in `execute_request`
1. `SELECT ... FROM hap.requests ... FOR UPDATE NOWAIT`
2. status checks (replay, denied, expired, not approved)
3. `SELECT ... FROM hap.approvals ... FOR UPDATE`
4. `SELECT ... FROM hap.resource ... FOR UPDATE` (this may wait)
5. `SELECT clock_timestamp() AS now`; if `now >= expires_at`: record `expired`, history row, return the committed expired reply
6. effect, consume approval, store result.

## Decide and read
`hap.decide` and `get_request` replace `SELECT NOW()` with `SELECT clock_timestamp() AS now` and `>=`, after their row lock.

## Statuses
Handlers keep the response computed inside the transaction in a local variable. If the commit fails, the failure reply is derived from that variable: prior status for `execute_request` is `executed` when the outcome was `replayed`, otherwise `approved`; creation uses the generated `request_id`. `hap.decide` reports `pending` from the status read inside the transaction. `build_rejection` accepts `status=None`.

## Integration test timing (not run by the builder)
All waits use the database clock (`clock_timestamp()` through a preparation connection), not the test host clock.
- C-09: TTL 8 s. Sequence: open MCP client, create, approve with the CLI, take the resource lock on a preparation connection, start `execute_request`, wait until a `hap_executor` backend reports `wait_event_type = 'Lock'`. Precondition asserted: database clock is at least 2 s before `expires_at` when the wait is seen (otherwise the test fails as invalid). Release after the database clock is 1.5 s past `expires_at`. Margins: 2 s before the deadline for the start, 1.5 s after it for the release.
- C-09 control: same flow, the lock is released as soon as the wait is observed, at least 2 s before `expires_at`.
- C-06: TTL 3 s, then wait until the database clock is 1 s past `expires_at`, then approve.
- C-07: TTL 8 s, approve (precondition asserted: status `approved` and at least 2 s remain), wait until 1 s past `expires_at`, execute.
- Each test ends with a positive control (default TTL, approve, execute, +1).
- At `1071c55` C-09 fails because the effect is applied after the deadline (Python-clock deadline, `NOW()` at transaction start, check before the resource lock).

## Tests
- Unit: `tests/unit/test_deadline.py`, `tests/unit/test_status_replies.py`, and the shared fake in `tests/unit/test_persistence.py`, updated for the new queries.
- Integration: `tests/integration/public.py` (helpers) and `tests/integration/test_deadline.py`. `tests/support.py` gains `extra_env` for the MCP client.
