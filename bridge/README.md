# HAP to TEAR evidence bridge (GF-02-TB1)

This component takes the record of **one HAP consent request** and seals it in a TEAR chain. Afterwards anyone can check, from copies and offline, that the record was not changed after import.

## Prior work and new work

| | What | Where |
| --- | --- | --- |
| Prior work | **TEAR**, a tamper-evident recorder anchored with RFC 3161 timestamps. AGPL-3.0-or-later. Pinned to commit `996e543302a88c30b530b91c6c393f7151a8885f`. Not modified and not copied here. It is not attributed to Kiro. | cloned into `.tear/` (gitignored) from the delivered bundle |
| Prior work | **HAP**, the consent gateway whose request is exported. Not modified. | `hap/` |
| New | Record export with two read-only roles, canonical manifest and digest, idempotent import through TEAR's `Interceptor`, seal, evidence package, offline check | `bridge/` |

TEAR is used through its own code: `canonicalize` and `sha256Hex` / `resultDigest` (pure modules), `Interceptor`, `ChainWriter.closeChain()`, `buildEvidencePackage()` and `verifyOffline()`.

## The claim

> The exported record of this consent request matches the manifest imported into a TEAR chain, and the anchored prefix of that chain covers the import.

It does **not** claim that every HAP effect is recorded live. That is a different design (option C) and is out of scope.

## What is imported

For one `request_id`, `export` writes four canonical JSON files (RFC 8785) and `manifest.json`:

- `request.json`: the row of `hap.requests`, read as `hap_agent`.
- `invocation_history.json`: the rows of `hap.invocation_history` for that request, ordered by `history_id`, read as `hap_agent`.
- `resource_snapshot.json`: all rows of `hap.resource` (counters A and B at export time), read as `hap_observer`.
- `export_meta.json`: `request_id`, the export time from the database `now()`, the roles used and the HAP commit given on the command line.

Only `hap_agent` and `hap_observer` are used, each in one `REPEATABLE READ` read-only transaction. A configuration with any other role (for example `hap_executor`) is refused before a secret file is read or a connection is opened. Passwords come from role-named files in `HAP_SECRET_DIR`, never from arguments, and are never printed.

The manifest digest is `SHA-256( "HAP/manifest/v1" || 0x00 || canonical manifest )`. The import is one TEAR operation: tool `import_run_manifest`, `callId = "hap-import-" + first 32 hex of the digest`. TEAR records `tool_call` (with an HMAC of the arguments) and `tool_result` (with the `resultDigest` of the incorporation object `HAP/incorporation/v1`). Anyone can recompute that digest without the pepper.

## Commands

```
node bridge/dist/src/cli.js export --request <uuid> --hap-commit <sha> --out <dir>
node bridge/dist/src/cli.js import --record <dir> --chain <chain.json>
node bridge/dist/src/cli.js seal   --chain <chain.json> --out <package-dir>
node bridge/dist/src/cli.js check  --record <dir> --package <package-dir>
```

Exit codes: 0 ok, 1 check failed, 2 bad input, 3 internal error.

Environment:

- `export`: `HAP_DB_HOST`, `HAP_DB_PORT`, `HAP_DB_NAME`, `HAP_SECRET_DIR` (same names as `hap/config.py`). Optional `HAP_BRIDGE_AGENT_ROLE` and `HAP_BRIDGE_OBSERVER_ROLE`, which exist only so that a wrong role can be configured and refused.
- `import` and `seal`: TEAR's own PostgreSQL 16 through `PGHOST`, `PGUSER`, `PGDATABASE` (and `PGPASSWORD`, `PGPORT` if needed). Never HAP's database.
- `import` and `seal`: `TEAR_HMAC_PEPPER` (lowercase hex, at least 64 characters), from the environment only. The CLI refuses a pepper given as an argument.
- `import` creates `chain.json` once, if it does not exist, from `BRIDGE_PEPPER_ID` and `BRIDGE_CHECKPOINTS_ROOT` (an ext4 directory), with optional `BRIDGE_CHAIN_ID` and `BRIDGE_TSA_ROOTS`. `chain.json` holds public values only, including the fixed `genesisTs`.

## Provisioning of the TEAR chain

TEAR provisions in a separate, explicit step. Its writer and recoverer never create the PostgreSQL schema or the checkpoint namespace. The bridge does it in one place:

- **Who and when.** `import` provisions a chain exactly once, when it creates `chain.json`: it writes `chain.json`, then calls TEAR's `provisionSchema` (TEAR's own PostgreSQL 16 database), then TEAR's `provisionNamespace(checkpointsRoot, chainId)`, and only then starts the writer. It prints `provisioned chain_id=<id>`. Both functions are TEAR's own and idempotent.
- **An existing chain is never re-provisioned.** If `chain.json` already exists, `import` provisions nothing. A missing namespace then surfaces as TEAR's `NAMESPACE_NOT_PROVISIONED` (exit 3, with the code), and a missing TEAR table as a database error with its SQLSTATE (exit 3). A lost or deleted namespace is not recreated silently, because TEAR's guarantee (Blueprint 5.1) depends on that. If a first import dies between writing `chain.json` and finishing provisioning, start again with a new `chain.json`.
- `seal` and `check` never provision.

`import` is idempotent. If the chain already holds the `tool_call` and a `tool_result` with the recomputed digest, it prints `already_imported` and appends nothing. If it finds a `tool_call` without a result, or a different digest, it stops with an error.

`check` runs from copies and offline. It verifies the record files against `manifest.json`, recomputes the manifest and incorporation digests, finds the matching `tool_result` in the package's `events.jsonl`, and runs TEAR's `verifyOffline`. It prints one line per check, TEAR's coverage lines unchanged, `IMPORT_ANCHORED` or `IMPORT_NOT_ANCHORED`, and then `CHECK_OK` or `CHECK_FAILED`. Without a TSA, `check` can still pass on chain integrity and prints `IMPORT_NOT_ANCHORED`. That is the honest result of policy P5 (DN-60).

## Limits

- **It is an import after the fact, not live recording.** A HAP effect that happened is not proven by TEAR. Only the record's integrity after import is.
- **The approval row is not in the record.** `hap.approvals` is not readable by `hap_agent` or `hap_observer`. The record has the request status, not the approval row. No grant was added, because that would touch `hap/`.
- **Anchoring.** Only the anchored prefix is protected against rewriting by the operator, and only with receipts held outside the operator's control (TEAR limits T3b and T6b). An unanchored tail is reported, not hidden.
- **The pepper is ephemeral per run.** `args_hmac` cannot be rechecked later. `result_digest` can.
- **Platform.** Linux on ext4 only, like TEAR. On Windows only the N1 tests run (they do not load `fs-ext`).
- `jsonb` values (`params`, `result`, `client_info`) are exported as `pg` parses them. Numbers outside the IEEE 754 double range would lose precision. Counter values are exported as text for that reason.

## Build and test

Use the Node 24 runtime of the work order, by explicit path, and a TEAR clone built in `.tear/` (`npm ci --ignore-scripts && npx tsc --declaration`).

```
cd bridge
npm install --ignore-scripts
npx tsc
node --test "dist/test/unit/*.test.js"      # N1
node --test --test-concurrency=1 "dist/test/n2/*.test.js"   # N2: Linux, ext4, HAP PG17, TEAR PG16
```

The N2 tests (TB1-R1 to TB1-R7) need `TB1_N2_REQUEST_ID` (a request created and approved through HAP's public interface), `TB1_N2_HAP_COMMIT` and `BRIDGE_CHECKPOINTS_ROOT`, plus the variables above. The harness sets a fresh random pepper per run.

## License

AGPL-3.0-or-later, the same as TEAR.
