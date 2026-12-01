# Tasks: GF-02-TB1 HAP to TEAR evidence bridge

Commit order: spec, failing tests (tag `tb1-red`), implementation, task marks (tag `tb1-close`).

- [x] 1. Spec: requirements, design, tasks; `.tear/` in `.gitignore`
- [x] 2. Scaffold `bridge/` (package.json pinned, lockfile, tsconfig) and TEAR toolchain check
- [x] 3. RED: stubs that throw `not implemented` and N1 tests
  - [x] 3.1 manifest golden vectors and one-byte change
  - [x] 3.2 deterministic `callId`
  - [x] 3.3 read-run with a fake client (roles, read-only, repeatable read, no password leak)
  - [x] 3.4 CLI argument refusals
- [x] 4. N2 tests TB1-R1 to TB1-R7 written (not run by the builder)
- [x] 5. GREEN: `manifest.ts`
- [x] 6. GREEN: `read-run.ts`
- [x] 7. GREEN: `cli.ts`
- [x] 8. `import.ts`, `seal.ts`, `check.ts` (verified by N2 only)
- [x] 9. `bridge/README.md` with the claim and the limits of order §7
- [x] 10. `tsc` clean, N1 green, tag `tb1-close`, bundle to `HapOutbox`

## GF-02-TB1-P2 (order 66c)

- [x] P2.1 Spec amendment (requirements, design, tasks)
- [x] P2.2 RED: flows/tear-ops seam with the old behavior, N1 tests for R-P1..R-P4 and R-P7, N2 R5 signal assertion (tag `tb1-p2-red`)
- [x] P2.3 GREEN: provision on first import only, no `42P01`-as-empty, `provisioned` line
- [x] P2.4 README and spec describe the step
- [x] P2.5 `tsc` clean, N1 green, tag `tb1-p2-close`, bundle from `tb1-close` to `tb1-p2-close` in HapOutbox
