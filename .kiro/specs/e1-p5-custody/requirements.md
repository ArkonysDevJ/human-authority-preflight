# E1-P5 Requirements: decision authority custody, "B minimal" (H08) and DN-32

Work order `GF-01-E1-P5` v1.1. Base: tag `e1-p4-close` = `8e8e34aa753958fa90ff13e63c6c6de46a9a312b`. Earlier packages are not yet validated by the Núcleo; this package builds on them as they are. Out of scope: H09 to H17; catalog, statuses and tool names do not change.

Inputs read: 33, 40, 42, 43, 47, 52, 53 and `48_N2-P2A_CONSOLIDACION-REVISIONES-Y-CONTRATO-DE-DATOS.md` (the inbox file name differs from the `48_DATA-CONTRACT-EXTRACT.md` named in the order; I used the data-contract table of DN-22 inside it).

## Requirements
- R1 New login role `hap_decider`. Its only privilege is `EXECUTE` on `hap.decide_request(uuid, boolean)` (plus `USAGE` on schema `hap`, needed to resolve the function). No privilege on any table.
- R2 `hap.decide_request(p_request_id uuid, p_approve boolean)` is `SECURITY DEFINER`, owned by a non-login, non-superuser role `hap_decision_owner` created by bootstrap, with a fixed `search_path = pg_catalog, pg_temp` and fully qualified object names. In one transaction it:
  1. locks the request row (`FOR UPDATE`); unknown request returns a rejection;
  2. rejects a request whose status is not `pending` or `approved` (reason `not pending`);
  3. if `clock_timestamp() >= expires_at` records `expired` and rejects (reason `expired`), for `pending` and also for `approved` requests, so the function never leaves or reports `approved` after the deadline;
  4. rejects an `approved` request before the deadline (reason `not pending`);
  5. otherwise inserts the approval bound to the request's id, operation and target and sets `approved` or `denied`.
  It returns a `jsonb` document: `decision` (`recorded` or `rejected`), `reason`, and `request` (the data-contract columns `request_id, operation, params, status, created_at, expires_at, result, outcome`).
- R3 `hap_executor` loses `INSERT` on `hap.approvals` (bootstrap revokes it, so already bootstrapped databases are corrected). It keeps `SELECT` and `UPDATE` there (consuming approvals) and its other grants. Bootstrap stays idempotent.
- R4 `python -m hap.decide` connects as `hap_decider`, reads only the secret file `hap_decider`, and executes exactly one statement: `SELECT hap.decide_request(%s, %s)`. Nothing is printed before the commit. A `rejected` decision prints an error on stderr and exits 1; a recorded decision prints the standard reply. History recording of the decision follows E1-P4: that package records agent invocations only, so the CLI writes no history row.
- R5 Bootstrap creates `hap_decision_owner` (NOLOGIN, no password) and `hap_decider` (LOGIN, password from the secret file `hap_decider`, set only when the role is created, as for the other roles). It reads one more secret file.
- R6 Compose and README: the tests service mounts a `decide` directory and `hap_decider` is added to the `bootstrap` and `tests` directories. The README Security Model states GF-INV-01 per DN-5 ("the gateway executor is the only ordinary custodian of write credentials on the governed resource during operation; bootstrap and administration of the integration environment are the declared exceptions") and lists the four login roles with their privileges and which are verified by tests.
- R7 (DN-32) A confirmed rollback during `request_operation` replies `outcome = rolled_back`, `status: null` and no `request_id`. `rejected` stays reserved for domain refusals; `indeterminate` keeps the pre-generated `request_id`.
- R8 After a failed decision transaction, `hap.decide` reports `status = pending` only when the function already returned a recorded decision (the request was certainly pending); otherwise `status: null`, since the CLI role cannot read the request.

## Expected results
- Unit (N1, executed): the CLI reads only `hap_decider`, connects as it, runs one function-call statement and no table statement; bootstrap composes the owner role and `hap_decider` safely and reads their files; the function SQL checks status and the database clock (`clock_timestamp()`, `>=`), fixes `search_path`, is `SECURITY DEFINER` and granted only to `hap_decider`; the executor has no `INSERT` on approvals; the DN-32 creation reply.
- Integration (written, not run by the builder): decider confinement by real attempts, executor cannot approve, C-11 by real attempts, decision flow, C-06 through the function, startup tests with the new role.

## Report items required by the order
(a) the unit test count difference between `efcd105` (166) and `8e8e34a` (165); (b) whether the decision expiry path can leave or report `approved` after the deadline (R2.3 answers it).
