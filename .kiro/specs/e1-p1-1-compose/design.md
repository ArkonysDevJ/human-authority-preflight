# E1-P1.1 Design

## Choice: a separate Compose file for the synthetic mode
Options: (a) one file with inert defaults such as `${HAP_SYNTH_BASE:-/nonexistent}`; (b) a second file.

Chosen: (b) `compose.synthetic.yaml`, with its own `name`, network, `db_synth` and `tests_synth`. Reasons: the main file then has no reference to synthetic variables, so the two modes cannot affect each other; a required-variable check stays possible in the synthetic file and fails only there; no placeholder path can silently mount a wrong directory. Cost: the image definition appears in both files.

## Files
- `compose.yaml`: `db`, `bootstrap`, `tests` only. Needs `HAP_SECRETS_BASE`.
- `compose.synthetic.yaml`: `db_synth`, `tests_synth`. Needs `HAP_SYNTH_BASE` and keeps `${HAP_SYNTH_BASE:?...}`. Run with `docker compose -f compose.synthetic.yaml ...`.
- Service names, secret file names, environment variables and test commands are unchanged.

## Test
`tests/unit/test_compose_modes.py` parses the README, takes the fenced commands under the "main suite" and "synthetic-password suite" headings, and reads the `-f` files of each `docker compose` command (default `compose.yaml`). It loads those files with PyYAML (new pinned dev dependency), walks all strings, and checks each required form against the variable set of the mode: `{HAP_SECRETS_BASE}` or `{HAP_SYNTH_BASE}`. `$$` escapes are ignored. It also checks that each mode's README section sets or names its variable.
