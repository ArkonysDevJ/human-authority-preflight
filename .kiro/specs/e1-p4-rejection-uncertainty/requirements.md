# E1-P4 Requirements: rejection history and uncertain outcomes (H06, H07)

Work order `GF-01-E1-P4`. Base: tag `e1-p3-close` = `0000e50355a0fba38e7b48c80e336996b04b5817`. E1-P3 is under independent validation; its behavior changes only where this package says so. Out of scope: H08 (roles and grants), H09 to H17.

Note: the order also names `48_DATA-CONTRACT-EXTRACT.md` and `51`; neither is in the inbox. This spec relies on the existing schema (`hap.invocation_history`, `hap.orphan_invocations`) and on the order text.

## Requirements
- R1 A domain outcome is a normal result. A rejection (pending, denied, expired, failed, approval missing, resource missing, unknown request, invalid input) commits its history row and any status transition it implies (`approved` or `pending` to `expired`), then the reply is sent. Nothing is raised out of the transaction for a rejection.
- R2 Every agent invocation is recorded with its outcome: create, read, execute, replay, every rejection. Invocations on a nonexistent request, and invalid inputs that create no request, go to `hap.orphan_invocations` (capped by the existing trigger). A malformed request id cannot be a UUID, so it is recorded under the nil UUID `00000000-0000-0000-0000-000000000000`; an invalid `request_operation` is recorded under a freshly generated UUID with the offered operation name cut to 128 characters.
- R3 A failure to record is never silenced. It aborts the transaction, so the reply is `rolled_back` (or `indeterminate`), never a success or a fabricated rejection.
- R4 Contention is not absence. `FOR UPDATE NOWAIT` is replaced by a bounded wait: `lock_timeout = 3000 ms` for the request row lock (`execute_request` and `get_request`). If the wait times out, no effect was attempted: outcome `rolled_back`, status as the request currently has it (unchanged by the call), and the invocation is recorded in a follow-up transaction. A request that does not exist is a rejection recorded as an orphan invocation.
- R5 After the request lock is obtained, waits for the approval and resource rows use `lock_timeout = 30000 ms`. This keeps the E1-P3 behavior (C-09: a long wait on the resource lock is allowed, and the deadline check after the last lock decides). The deadline is still checked with `clock_timestamp()` after the last lock.
- R6 Error phase is preserved:
  - a statement fails before commit and the rollback is confirmed: `RolledBackError`, outcome `rolled_back`;
  - the rollback cannot be confirmed (connection closed or broken), or the commit result is unknown: `IndeterminateError`, outcome `indeterminate`, `status: null`, the reply tells the caller to read the request with `get_request`;
  - the database rejects the commit (SQLSTATE present): `rolled_back`.
  Never infer "no effect" from an error that leaves the result unknown. The driver's category (SQLSTATE) is kept on the exception, not shown in replies (GF-INV-10).
- R7 Statuses, outcomes, tool names, CLI commands, catalog, roles and grants do not change. Creation keeps the E1-P3 rule: a confirmed rollback during creation is reported as `outcome = rejected`, `status: null`, because no request exists (DN-18). This is the only place where a confirmed rollback is not reported as `rolled_back`.
- R8 `hap.decide` is unchanged except that its transaction now classifies failures with R6.
- R9 The README sentence about the invocation history changes only if it becomes inaccurate.

## Expected results (N1, executed)
Each rejection path: one commit after the record, no rollback, no exception out of the transaction. Unknown request: orphan row, rejection. Lock timeout: `rolled_back` with the current status and a recorded follow-up. Failure before commit: `rolled_back`. Unconfirmed rollback and commit connection loss: `indeterminate`, `status: null`. Failed record: not silenced.

## Integration tests (written, not executed by the builder)
H06-pending, H06-denied, H06-expired, H06-unknown, H06-success-and-replay, C-08, C-10 as in the order. The lost-commit case (`indeterminate`) is covered by N1 only.
