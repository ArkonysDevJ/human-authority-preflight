# Requirements: GF-02-TB1 HAP to TEAR evidence bridge

Source: work order GF-02-TB1 (v1, 30/11/2026). Authority: DN-57 to DN-62, DN-66, DN-70.

## Purpose

A small component under `bridge/` takes the record of one HAP consent request and seals it in a TEAR chain. Anyone can then check, from copies and offline, that the record was not changed after import.

The claim (DN-60), and nothing wider:

> The exported record of this consent request matches the manifest imported into a TEAR chain, and the anchored prefix of that chain covers the import.

It does not claim that every HAP effect is recorded live (option C, out of scope).

## Scope rules

- R-S1. TEAR is a declared dependency pinned to `996e543302a88c30b530b91c6c393f7151a8885f`. It is not modified and not copied into this repository. It is cloned into `.tear/` (gitignored) from the delivered bundle.
- R-S2. Only the portable Node v24.23.0 runtime provisioned by the Núcleo is used, by explicit path. `PATH` is changed only for a single process.
- R-S3. npm dependencies live in `bridge/` and `.tear/`, pinned exactly. The only runtime dependency besides TEAR is `pg` 8.16.3.
- R-S4. `hap/`, `tests/`, `compose*.yaml` and `pyproject.toml` are not touched. All new files are under `bridge/`, plus one `.gitignore` line (`.tear/`).
- R-S5. No Docker. N2 tests are written but not run by the builder.

## Functional requirements

### Record (expediente)

- R-1. Input: one `request_id` (canonical lowercase UUID) and a HAP PostgreSQL connection.
- R-2. Only two roles are used. `hap_agent` reads `hap.requests` (the one row) and `hap.invocation_history` (rows of that request, ordered by `history_id`). `hap_observer` reads `hap.resource` (all rows).
- R-3. One read-only transaction per role, isolation `REPEATABLE READ`.
- R-4. Any configured role other than `hap_agent` (agent side) or `hap_observer` (observer side) is refused before a secret file is read and before any connection is opened.
- R-5. Passwords come from role-named files in `HAP_SECRET_DIR`, with the convention of `hap/config.py` (one trailing newline removed, nothing else). They are never read from argv, never printed and never put in an error.
- R-6. The record is four canonical JSON (RFC 8785, TEAR `canonicalize`) files: `request.json`, `invocation_history.json`, `resource_snapshot.json`, `export_meta.json`. `export_meta.json` has `request_id`, the export time read from the database (`now()`), the HAP roles used and the HAP commit given on the command line.
- R-7. Timestamps are exported as PostgreSQL returns them, in UTC ISO-8601 text. JavaScript does not reformat them.
- R-8. Known limit, declared: `hap.approvals` is not readable by these roles, so the record has the request status but not the approval row. No grant is added.

### Manifest

- R-9. `manifest.json` is canonical JSON with `schema` = `HAP/manifest/v1`, `request_id`, and `files` sorted by name, each `{name, bytes, sha256}`.
- R-10. Manifest digest = lowercase hex SHA-256 over UTF-8 `HAP/manifest/v1` + `0x00` + canonical manifest bytes.
- R-11. Golden vectors in the N1 tests are derived independently of the code under test.

### Import into TEAR

- R-12. One dedicated chain per run, on TEAR's own PostgreSQL 16 database, never HAP's.
- R-13. The import is one `Interceptor` operation: `taskId` = `request_id`, tool `import_run_manifest`, `callId` = `hap-import-` + first 32 hex characters of the manifest digest, `args` = `{"manifest_digest": <hex>}`. The tool returns `{"schema":"HAP/incorporation/v1","request_id":…,"manifest_digest":…,"files":<count>}`.
- R-14. `genesisTs` is fixed per chain and stored in `chain.json` so a restart does not cause `CHAIN_INITIALIZATION_CONFLICT`.
- R-15. `TEAR_HMAC_PEPPER` comes from the environment only and is never written anywhere.
- R-16. Idempotency: before calling, look for a `tool_call` with that `call_id`.
  - `tool_call` and a `tool_result` whose `result_digest` equals the recomputed incorporation digest: report `already_imported`, append nothing.
  - `tool_call` without `tool_result`, or with a different digest: stop with a clear error, no blind retry.
- R-17. `writer.close()` is always called in `finally`.

### Seal, package, check

- R-18. `seal` calls `closeChain()`, writes the `CloseResult` to `seal.json`, then builds the evidence package with `buildEvidencePackage()` into a new directory.
- R-19. `check` works from copies and offline. It verifies each record file against `manifest.json`, recomputes the manifest digest and the incorporation digest, finds the matching `tool_result` in the package `events.jsonl`, and runs TEAR `verifyOffline`.
- R-20. `check` prints one line per check and then `CHECK_OK` or the first failure. Exit 0 or 1. TEAR coverage lines (`VERIFIED_ANCHORED a..b`, `VALID_UNANCHORED …`) are printed unchanged. It states whether the import sequence number is inside the anchored range. Without a TSA it still passes on chain integrity and prints `IMPORT_NOT_ANCHORED`.

### CLI

- R-21. Commands `export`, `import`, `seal`, `check` as in the order §5. Exit codes: 0 ok, 1 check failed, 2 bad input, 3 internal error. Nothing secret reaches stdout or stderr.
- R-22. The CLI refuses a missing or malformed `request_id`, a non-empty output directory and a pepper passed as an argument.

## Tests

- R-T1. N1 (`node --test` after `tsc`): golden vectors (non-ASCII file name, empty history), one changed byte changes `sha256` and digest, `read-run` with a fake client (roles, refusal, read-only and repeatable read, no password leak), CLI argument refusals, deterministic `callId`.
- R-T2. N2 (written, not run here): TB1-R1 to TB1-R7 of the order §4.
- R-T3. RED first with stubs that throw `not implemented`, each step committed.

## Documentation

- R-D1. `bridge/README.md` states what is prior work (TEAR) and what is new, the claim above, and the limits of order §7: import after the fact, approval row absent, anchored prefix only (TEAR T3b, T6b), ephemeral pepper per run, Linux on ext4 only.
