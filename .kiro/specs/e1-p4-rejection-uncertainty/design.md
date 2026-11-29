# E1-P4 Design

## Result types
`execute_request`, `get_request` and `create_request` return replies for every domain outcome. Rejections of an existing request carry the request's status, `outcome = rejected` and a short `reason`. Unknown or invalid inputs return `build_rejection(...)` (status `rejected`, as before).

## Executor
- `_reject(conn, request, reason)`: history row `rejected`, reply with current status.
- `_record_orphan(conn, request_id, operation)`: insert into `hap.orphan_invocations` with outcome `rejected`; errors propagate.
- `_set_lock_timeout(conn, ms)`: `SELECT set_config('lock_timeout', '<ms>ms', true)`, transaction-local, a statement that does not start with `SET`.
- `record_rollback(conn, request_id)`: used by the follow-up transaction: reads the status, writes a history row `rolled_back` (or an orphan row when the request does not exist) and returns the status.
- `execute_request` order: set 3 s timeout, lock request (`FOR UPDATE`), unknown request returns orphan rejection, replay, denied/expired/failed rejections, pending rejection (lazily records `expired` if the deadline passed), set 30 s timeout, approval lock, resource lock, `clock_timestamp()` check, effect.

## db.py and errors
- `DatabaseError` carries `sqlstate`. `RolledBackError` carries `lock_timeout` (SQLSTATE 55P03).
- `transaction()` classifies body failures: a database failure is rolled back; if the rollback is confirmed it raises `RolledBackError`, otherwise `IndeterminateError`. Other exceptions roll back and propagate unchanged.

## Handlers
One helper runs a tool call in a transaction. On `RolledBackError` for execute and read, a follow-up transaction records the `rolled_back` invocation and reads the status; if the follow-up fails the reply states `rolled back; invocation not recorded`. For execute the status is the one computed inside the failed transaction when available, otherwise the one read by the follow-up. Creation maps a confirmed rollback to `rejected` (R7).

## Choices to confirm
- 3 s request-lock timeout and 30 s for later waits (R4, R5): the second value exists so that E1-P3's C-09 stays valid. The Núcleo may prefer one value.
- Follow-up transaction for lock timeouts (R4): needed to record the invocation, since the aborted transaction cannot write.
- Nil and generated UUIDs for orphan records (R2): the orphan table requires a UUID.

## Tests
- Unit: `tests/unit/test_rejections.py` (fake connection with fault injection; real modules). Existing P2/P3 unit tests updated where the contract changed (`NOWAIT`, error before commit).
- Integration: `tests/integration/test_rejections.py` using `tests/integration/public.py`.
