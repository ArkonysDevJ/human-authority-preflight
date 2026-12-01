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
