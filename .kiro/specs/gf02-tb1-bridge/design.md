# Design: GF-02-TB1 HAP to TEAR evidence bridge

## Layout

```
bridge/
  package.json  package-lock.json  tsconfig.json  README.md
  src/manifest.ts   pure: manifest, digests, callId, incorporation object, file verification
  src/read-run.ts   HAP read (injected client factory), record files, record writer
  src/chain-config.ts   chain.json: create once, load (public values only)
  src/flows.ts      import and seal flows behind the TearOps seam (N1 with fakes)
  src/tear-ops.ts   the real TEAR calls (provisioning, lookup, append, close, package); N2 only
  src/import.ts     TEAR import through Interceptor, idempotent (N2)
  src/seal.ts       closeChain + evidence package (N2)
  src/check.ts      offline check (N2 end to end)
  src/cli.ts        argument handling; heavy modules loaded with dynamic import()
  test/unit/*.test.ts   N1
  test/n2/*.test.ts     N2
```

Build: `tsc` to `bridge/dist/`. Tests: `node --test dist/test/unit/*.test.js`. Everything runs with the portable Node 24.23.0 by explicit path.

## TEAR as a dependency

`"tamper-evident-agent-recorder": "file:../.tear"`. TEAR has no `exports` or `main`, so the bridge uses deep imports of `dist/src/...`. N1 imports only the pure modules: `json/jcs.js` and `crypto/digests.js`. Anything that reaches `fs-ext` (writer, lock, interceptor) is imported only by `import.ts` and `seal.ts`, and those are loaded with dynamic `import()` from the CLI, so N1 tests of the CLI never load them. `check.ts` imports `verify/verify.js` (pure: no PostgreSQL, no network).

`bridge/tsconfig.json` copies TEAR's strict flags and sets `skipLibCheck: true` because TEAR's declaration files are consumed as is.

## Manifest (src/manifest.ts)

- `buildManifest(requestId, files)`: `files` is a list of `{name, content}`. Entries are sorted by name using JavaScript string order (UTF-16 code units, the same order JCS uses for keys). Each entry has `bytes` = content length in bytes and `sha256` of the content.
- `manifestBytes(m)` = TEAR `canonicalBytes(m)`.
- `manifestDigest(m)` = `sha256Hex(concat(utf8("HAP/manifest/v1"), 0x00, manifestBytes(m)))`. The prefix is a constant in one place and tested by golden vectors computed outside the code.
- `callIdFor(digest)` = `"hap-import-" + digest.slice(0, 32)`.
- `incorporationObject(m, digest)` = `{schema:"HAP/incorporation/v1", request_id, manifest_digest, files: m.files.length}`.
- `incorporationDigest` = TEAR `resultDigest(incorporationObject)`.
- `verifyRecordFiles(manifest, readFile, listFiles)`: every listed file must exist with the same `bytes` and `sha256`; any extra file other than `manifest.json` fails. It returns the first failing file name or `null`.

## Read run (src/read-run.ts)

- `SqlClient` is a small interface (`connect`, `query`, `end`). `ClientFactory` builds one from `{role, password, host, port, database}`. The default factory wraps `pg.Client`; tests pass a fake.
- Settings: `HAP_DB_HOST`, `HAP_DB_PORT`, `HAP_DB_NAME`, `HAP_SECRET_DIR` (same names as `hap/config.py`). Roles: `HAP_BRIDGE_AGENT_ROLE` and `HAP_BRIDGE_OBSERVER_ROLE`, defaulting to `hap_agent` and `hap_observer`. They exist so a wrong role can be configured and refused (TB1-R7).
- `assertRoles(agent, observer)` runs first. It throws `RoleRefusedError` before any file read or connection.
- Password: `readPassword(secretDir, role)` mirrors `hap/config.py::load_password` (role is a plain file name, one trailing `\n` or `\r\n` removed, empty is an error). Error text never contains file content.
- One transaction per role: `BEGIN`, then `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY`, then the selects, then `COMMIT`. The client is always ended.
- Timestamps are produced in SQL: `to_char(col AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')`. `bigint` columns are selected as text so no precision is lost. `jsonb` columns arrive parsed by `pg`; they hold catalog parameters and results (small integers and strings).
- Every failure inside the read is rethrown as `ReadRunError` with a fixed message that names the stage (`connect`, `request`, `history`, `resource`) and nothing from the driver. The password string is also scrubbed from any message as a second guard.
- A request that does not exist is `RequestNotFoundError`.
- `writeRecord(record, dir)` writes the four files and `manifest.json`. The directory must be missing or empty.

## Import (src/import.ts, N2)

`chain.json` (public values only): `chainId`, `genesisTs`, `pepperId`, `profile` (`base`), `checkpointsRoot`, `tsaRootsPath`. It is created by `import` on first use when absent, from `BRIDGE_PEPPER_ID`, `BRIDGE_CHECKPOINTS_ROOT`, optional `BRIDGE_CHAIN_ID` (default a random lowercase UUID) and optional `BRIDGE_TSA_ROOTS` (default `.tear/certs/tsa_roots.pem`). It is written once and never overwritten, so `genesisTs` stays fixed.

Steps:

1. Read `manifest.json`, verify the record files against it (stops on mismatch), compute digest, `callId`, incorporation object and its digest.
2. Idempotency lookup (read-only, documented direct query): own `pg.Client` from the `PG*` environment, `BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY`, TEAR's own `LOAD_EVENTS_SQL`, then `COMMIT`. Rows are parsed with TEAR's `checkSqlRow`. A missing `tear_events` table is an error (SQLSTATE in the message), never an empty chain: the schema exists because `import` provisioned it when it created `chain.json` (amendment P2). Only `payload.event_type`, `call_id`, `seq` and `result_digest` are read. This is the only direct query on TEAR tables. It runs before the writer starts, so `already_imported` needs no pepper.
3. If a `tool_call` with the `callId` exists: a matching `tool_result` with equal `result_digest` and no `error_type` gives `already_imported`. Anything else raises `ImportConflictError` (exit 3, clear message).
4. Otherwise `Interceptor.start({... profile:'base', genesisTs, pepperId, bundleBytes, pg:{}}, process.env)`, register `import_run_manifest`, call `callTool(requestId, 'import_run_manifest', callId, {manifest_digest})`, and `writer.close()` in `finally`.
5. Test hook for TB1-R5: if `BRIDGE_TEST_KILL_AFTER_RESULT=1`, the process kills itself with SIGKILL after `callTool` returns and before it prints. The variable is unset in production, and the check is one line.

Output on stdout: `imported call_id=<id> seq=<n>` or `already_imported call_id=<id> seq=<n>`.

## Seal (src/seal.ts, N2)

Open `ChainWriter` with the values of `chain.json`, call `closeChain()`, `close()` in `finally`. Write `seal.json` next to `chain.json` with `result`, `branch` and, if present, the anchor outcome (`kind`, `k`, `tsa` or `errorType`). Then `buildEvidencePackage({checkpointsRoot, chainId, pg:{}, bundleBytes, outDir})`. The public `tsa_roots.pem` and `seal.json` are copied into the package so `check` needs nothing else.

## Check (src/check.ts)

Inputs: the record directory and the package directory. All checks run even after a failure, so the output shows which layer broke (TB1-R2 needs the TEAR line to pass while the record fails).

1. `PASS|FAIL record_files <name>`: files against `manifest.json`.
2. `PASS|FAIL manifest_digest <hex>` and `incorporation_digest <hex>`: recomputed.
3. `PASS|FAIL tool_result seq=<n>`: parse `events.jsonl`, find the `tool_call` with `call_id`, `task_id` = `request_id` and `tool_name` = `import_run_manifest`, and the `tool_result` with the same `call_id`, `error_type` null and `result_digest` equal to the incorporation digest.
4. `verifyOffline({logPath, checkpointsPath, bundlePath})` of TEAR. Its stdout lines are printed unchanged. Exit 0 is PASS. A non-zero exit prints the TEAR line (for example `HASH_MISMATCH 3`) and fails.
5. Coverage: if TEAR printed `VERIFIED_ANCHORED 0..b` and the `tool_result` seq is at most `b`, print `IMPORT_ANCHORED seq=<n> range=0..<b>`. Otherwise print `IMPORT_NOT_ANCHORED seq=<n>`. This does not change the exit code.

The import sequence number is that of the `tool_result`. The last line is `CHECK_OK` or `CHECK_FAILED <first failure>`.

## CLI (src/cli.ts)

`run(argv, env, io, deps)` returns the exit code and is the unit under test. Parsing is strict: a known command, each flag exactly once, no unknown flag. Any flag whose name contains `pepper` is refused with a message that the pepper is read from the environment only. `--request` must match the lowercase UUID form, `--hap-commit` 40 lowercase hex, `--out` must be missing or an empty directory, `seal --out` must not exist. A main guard runs `run(process.argv.slice(2), …)` only when the file is the entry point. Exit codes: 0, 1 (check failed), 2 (bad input, role refused, request not found), 3 (anything else). Error output uses the error class and a fixed message, never the raw driver message.

## Risks and decisions

- Idempotency lookup reads TEAR tables directly because TEAR has no public read API for rows. The query is TEAR's own `LOAD_EVENTS_SQL`, in a read-only transaction.
- `check` treats TEAR exit code 2 (input unavailable) as a failed check, since the package is not usable.
- `chain.json` creation by `import` is an addition to the CLI of the order. It keeps the flags of §5 unchanged and uses environment variables only for creation.

## Amendment GF-02-TB1-P2: provisioning (design)

Seam. The flows move to `src/flows.ts` (no TEAR runtime import that needs `fs-ext`, so N1 can load it). They take a `TearOps` object whose members have the signatures of the real calls: `provisionSchema(pg: ClientConfig): Promise<void>`, `provisionNamespace(root, chainId): string`, `findImport`, `appendImport` (`Interceptor.start`, `callTool`, `writer.close()` in `finally`), `sealChain` and `buildPackage`. `src/tear-ops.ts` holds the real implementation and is the only place that imports TEAR's writer, interceptor and namespace modules. `import.ts` and `seal.ts` stay as thin entry points that pass the real ops.

Import order for a new chain: `ensureChainConfig` reports `created`; if true, `ops.provisionSchema({})`, `ops.provisionNamespace(checkpointsRoot, chainId)`, print `provisioned chain_id=<id>`; then the lookup and the append. If `chain.json` existed, no provisioning member is called.

Errors. `TearError` is reported as `error: TEAR refused the operation (<code>)` with exit 3 (exit 2 for the two pepper codes). An error carrying a five-character SQLSTATE is reported as `error: TEAR database error (<sqlstate>)`, exit 3. The lookup no longer maps `42P01` to an empty chain.

Known edge, declared. If the process dies after `chain.json` is written and before provisioning completes, the next run sees an existing `chain.json` and does not provision (R-P2). The operator then gets `NAMESPACE_NOT_PROVISIONED` or a missing-table error and must start again with a new `chain.json`. This follows the order: provisioning is never inferred from a missing namespace.
