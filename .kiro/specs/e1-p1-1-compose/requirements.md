# E1-P1.1 Requirements: Compose mode separation (F01)

Work order `GF-01-E1-P1.1` v1.1. Scope: Compose files, README, one new unit test and this spec. Nothing under `hap/`, `tests/integration/`, `tests/synthetic/`, roles or the secret file contract changes. H04 is out of scope.

## Problem
Compose interpolates every string of every loaded file, in all services, before it applies profiles. `${HAP_SYNTH_BASE:?...}` in the profiled `db_synth` service therefore breaks `docker compose config` when only `HAP_SECRETS_BASE` is set.

## Requirements
- R1 Main mode: with only `HAP_SECRETS_BASE` set, the Compose files named by the README main-suite commands interpolate without a missing required variable.
- R2 Synthetic mode: with only `HAP_SYNTH_BASE` set, the Compose files named by the README synthetic-suite commands interpolate without a missing required variable.
- R3 A remaining `${NAME:?...}` or `${NAME?...}` fails only in the mode that needs `NAME`, and its message names it.
- R4 The README gives complete and exact commands for each mode, and says which variable each mode needs.
- R5 The README provenance section keeps the Claude Sonnet 4.5 statement and adds that E1-P1 and later packages use Claude Sonnet 5.5.

## Expected results
- Unit test `tests/unit/test_compose_modes.py` approximates Compose: for each mode it loads the files named by that mode's README commands, walks every string in every service (profiled or not), and asserts that each required-variable form names a variable the mode sets.
- At `ef55a06` both modes fail (main meets `HAP_SYNTH_BASE` in `db_synth`; synthetic loads `compose.yaml`, which needs `HAP_SECRETS_BASE`).
- After the fix both pass. The Núcleo's `docker compose config -q` remains the real verification.
