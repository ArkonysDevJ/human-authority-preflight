# E1-P7 Requirements: corrective package (C-10 follow-up bound, C-18 positive tests)

Work order `GF-01-E1-P7` v1. Base: `b3eaafe02acff2e9a3263e9840f2f40ef0f521a8`, the Núcleo's documentation commit (only `README.md` differs from `c422c4e`), imported by fast-forward (bundle SHA-256 `864ABF60...F95C56` verified). Close tags `e1-p3-close` to `e1-p6-close` are unchanged. The README is not edited. Section 3.4 of the order (bounded wait inside `hap.decide_request`) is **not authorized** by the launch message and is not done; `hap.decide_request` is untouched.

## Cause (from the order, section 2)
C-10: the follow-up transaction writes `hap.invocation_history`. The foreign key to `hap.requests` takes `FOR KEY SHARE` on the parent row, which conflicts with another transaction's `FOR UPDATE`. The follow-up set no `lock_timeout`, so it waited for the holder (10.2 s in the Núcleo's experiment; unbounded in general). C-18: the two positive tests close stdin right after the requests; the server can lose its answers (end-of-stream anomaly). The BOM reader is not the cause.

## Requirements
- R1 The follow-up transaction sets a transaction-local `lock_timeout` before its first write. The foreign key is kept.
- R2 When the follow-up cannot record the invocation (timeout, connection failure, commit failure, any error), the reply stays `outcome = rolled_back` with `reason = "rolled back; invocation not recorded"`. Nothing claims a record that was not committed. A follow-up failure never changes a confirmed rollback into another outcome.
- R3 `status` after such a rollback: the status the follow-up read before its write failed (a plain read is not blocked by a row lock and is an observation); `null` when nothing was read. For `execute_request` the status computed inside the failed transaction (before a failed commit) still has priority, as in E1-P4.
- R4 Total reply time under contention is bounded: request-row wait 3000 ms (`REQUEST_LOCK_TIMEOUT_MS`) plus follow-up wait 2000 ms (`FOLLOW_UP_LOCK_TIMEOUT_MS`) plus connection and statement overhead. Declared bound for the integration test: 5 s of waits plus a 4 s margin.
- R5 Writes that can wait on the foreign key's lock, and how each is bounded:
  1. follow-up history insert in `record_rollback`: bounded by R1 (new);
  2. history inserts in `get_request`: same transaction, `lock_timeout` 3000 ms set before the first statement (E1-P4);
  3. history inserts in `execute_request` (replay, rejection, executed, expired): written after this transaction took the request row lock itself, so they cannot wait on another holder;
  4. history insert in `create_request`: the parent row is new in the same transaction;
  5. orphan inserts: no foreign key, no wait on a request row.
- R6 C-18 positive tests negotiate step by step: write the bytes (optional BOM plus `initialize`), wait for the reply, send `notifications/initialized` and `tools/list`, wait for the reply, check the three tools, only then close stdin; bounded reads with a deadline, no fixed sleep. The negative tests (two BOMs, junk, BOM then junk) keep requiring that the process ends by itself, non-zero, with no successful `initialize`. `hap.bom` and the SDK are not changed.
- R7 No test is deselected or skipped. Public reply shape, closed reasons, roles, grants and statuses do not change.

## Known limitation (reported, not fixed)
When stdin closes right after the requests, the server may close its channels before answering `tools/list` (`anyio.ClosedResourceError`). Clients should wait for replies before closing stdin.

## Expected results
- Unit (executed): bound set before the first follow-up write; DN-36 reply when the follow-up write fails or times out; no outcome other than `rolled_back` after a confirmed rollback; status rule.
- Integration (written, not run by the builder): C-10 with the lock held longer than every bound: the reply arrives while the lock is held, within the bound; `rolled_back`, same `request_id`, DN-36 reason, counters unchanged; after the release a retry executes once (+1 on A, B unchanged). C-18 positive tests as in R6.
