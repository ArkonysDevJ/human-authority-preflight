# E1-P3 Requirements: deadline on the database clock (H05), statuses (DN-18), public README

Work order `GF-01-E1-P3`. Base: `1071c55d16a829e2683a0fc9e778fd5ff22c3f29` (the Núcleo's documentation commit, fast-forwarded on top of `9b78d6c`). Out of scope: H06 to H17, Compose, the secret contract, `tests/synthetic/`.

## H05 requirements
- R1 `created_at` and `expires_at` are set by the database when the request row is inserted: `created_at = clock_timestamp()`, `expires_at = created_at + HAP_REQUEST_TTL_SECONDS`. Python no longer computes either. The request id is still generated before the insert.
- R2 In `execute_request` the authorizing check runs inside the effect transaction, after the last lock relevant to the effect (request, approval, resource) and immediately before the effect, using `clock_timestamp()`.
- R3 Boundary: expired when `clock_timestamp() >= expires_at`. The effect is authorized only when `clock_timestamp() < expires_at`.
- R4 A decision (approve or deny) that arrives at or after the deadline is rejected (C-06), using the same rule after the request row lock.
- R5 `expired` is recorded lazily and the record is committed: an expired `execute_request` writes `status = expired` and returns a reply with `status = expired`, `outcome = rejected`, `reason = expired`, without raising (a raise would roll the record back). `get_request` uses `clock_timestamp()` and `>=` too.

## Status requirements (DN-18)
`unknown` is removed.
- S1 Confirmed rollback of `execute_request`: `status` is the status the request had before the call (`approved`, or `executed` when the call was a replay), `outcome = rolled_back`.
- S2 Confirmed rollback of a decision: `status = pending` (the status read before), `outcome = rolled_back`. The CLI prints the reply object on stderr and exits 1.
- S3 Indeterminate commit: `status = null`, `outcome = indeterminate`, reason tells the caller to read the request with `get_request`. Never stored. For `hap.decide` the same object goes to stderr.
- S4 Indeterminate during creation: the reply includes the `request_id` generated before the insert, `status = null`, `outcome = indeterminate`. The caller reconciles with `get_request`. A later `request_operation` creates a different request that needs its own approval. No other reconciliation mechanism is built.
- S5 Confirmed rollback during creation: no request exists. `outcome = rejected`, `status = null`, short non-diagnostic reason.
- S6 Confirmed rollback of `get_request`: the order does not define the prior status; the reply uses `status = null` (no claim). Raised as a question.

## README requirements
- D1 Rewrite five statements to state mechanism and current verification status: exactly-once execution; approval binding (composite foreign key, not cryptography); complete audit trail; "three isolated processes" (separate processes, separate database roles, not OS-isolated); "enforces 10 invariants" (design targets, with the criteria that currently have passing tests, consistent with the existing "Current verification status" paragraph).
- D2 Clone instructions: `git clone https://github.com/ArkonysDevJ/human-authority-preflight.git`, `cd human-authority-preflight`.
- D3 Provenance states that the Núcleo authored commit `1071c55` (documentation only). Nothing else in the README changes.

## Expected results
Unit (N1, executed): creation takes both timestamps from SQL; the authorizing check is a `clock_timestamp()` query after the three lock statements and before the effect; `now == expires_at` is rejected and `expires_at - 1 microsecond` is accepted; expired replies commit; each status case above. Integration (written, not run by the builder): C-09, C-09 control, C-06, C-07.
