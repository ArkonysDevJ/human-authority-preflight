# E1-P7 Design

## executor.py
- `FOLLOW_UP_LOCK_TIMEOUT_MS = 2000`.
- `record_rollback(conn, request_id, observed)`: first `_set_lock_timeout(conn, FOLLOW_UP_LOCK_TIMEOUT_MS)`, then the plain read of the status (stored in `observed["status"]` right after the read), then the write. The write is the history insert (foreign key) or the orphan insert.

## tools.py
`_follow_up(config, request_id)` returns `(recorded, status)`. It passes an `observed` dict to `record_rollback` and, on any exception, returns `(False, observed.get("status"))`. The follow-up uses its own connection and `transaction()`, so a failed write is rolled back and never committed. `_failure` already maps `recorded = False` to `rolled back; invocation not recorded` and keeps `outcome = rolled_back`.

## Tests
- Unit: `tests/unit/test_followup_bound.py` with fake connections: the follow-up `set_config('lock_timeout', '2000ms')` statement precedes its first write; a follow-up that fails with a lock timeout, a connection failure, a read failure or a commit failure leaves `rolled_back`, the DN-36 reason, no claim of a record, the status read before the failure or `null`.
- Integration (not run by the builder):
  - `test_c10_lock_timeout_is_a_confirmed_no_effect` (in `tests/integration/test_rejections.py`) is rewritten: a preparation connection holds the request row lock; the call is timed with the monotonic clock (not a sleep) and must return while the lock is still held, within 3 s + 2 s + 4 s margin; reply `rolled_back`, same request id, DN-36 reason, counters unchanged; the lock is released; a retry executes once (+1 on A, B unchanged).
  - `test_c18_clean_stream_negotiates` and `test_c18_one_bom_is_accepted` use a step-by-step helper in the test module: a reader thread queues stdout lines, `reply(id)` waits on the queue with a deadline, stdin is closed only after the `tools/list` answer, then the process must exit with code 0 within a deadline.
