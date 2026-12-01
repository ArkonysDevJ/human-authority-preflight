# Tasks: GF-02-TB1 HAP to TEAR evidence bridge

Commit order: spec, failing tests (tag `tb1-red`), implementation, task marks (tag `tb1-close`).

- [ ] 1. Spec: requirements, design, tasks; `.tear/` in `.gitignore`
- [ ] 2. Scaffold `bridge/` (package.json pinned, lockfile, tsconfig) and TEAR toolchain check
- [ ] 3. RED: stubs that throw `not implemented` and N1 tests
  - [ ] 3.1 manifest golden vectors and one-byte change
  - [ ] 3.2 deterministic `callId`
  - [ ] 3.3 read-run with a fake client (roles, read-only, repeatable read, no password leak)
  - [ ] 3.4 CLI argument refusals
- [ ] 4. N2 tests TB1-R1 to TB1-R7 written (not run by the builder)
- [ ] 5. GREEN: `manifest.ts`
- [ ] 6. GREEN: `read-run.ts`
- [ ] 7. GREEN: `cli.ts`
- [ ] 8. `import.ts`, `seal.ts`, `check.ts` (verified by N2 only)
- [ ] 9. `bridge/README.md` with the claim and the limits of order §7
- [ ] 10. `tsc` clean, N1 green, tag `tb1-close`, bundle to `HapOutbox`
