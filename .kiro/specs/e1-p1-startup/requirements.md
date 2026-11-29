# E1-P1 Requirements: startup correction (H01, H02)

Work order `GF-01-E1-P1`. Only the two startup findings are in scope. Findings H03 to H17 are not touched.

## R1. Required database variables (H01)
- R1.1 `HAP_DB_HOST`, `HAP_DB_PORT`, `HAP_DB_NAME` are required. There are no defaults.
- R1.2 If one is missing, the process exits non-zero and its message names the variable.
- R1.3 The README states that they are required.

## R2. Secret files (H01)
- R2.1 `HAP_SECRET_DIR` is a directory. Each file is named exactly like a login role, with no extension (`hap_executor`).
- R2.2 The content is the role password. One trailing newline (`\n` or `\r\n`) is removed. Nothing else is altered (no other whitespace stripping, no BOM handling).
- R2.3 Each process reads only the file of the role it connects as:

| Process | Connects as | Reads |
| --- | --- | --- |
| `hap.mcp_server` | `hap_executor` | `hap_executor` |
| `hap.decide` | `hap_executor` | `hap_executor` |
| `hap.observe` | `hap_observer` | `hap_observer` |
| `hap.bootstrap` | `HAP_BOOTSTRAP_USER` (default `postgres`) | `<HAP_BOOTSTRAP_USER>`, `hap_executor`, `hap_agent`, `hap_observer` |

- R2.4 Each process works when `HAP_SECRET_DIR` holds only its listed files.
- R2.5 A missing or empty file makes the process exit non-zero with a message that names the file and never shows a password.
- R2.6 `HAP_REQUEST_TTL_SECONDS` is unchanged.

## R3. No secrets in text (H01, H02)
- R3.1 Connections use keyword parameters. No URI is built with a password.
- R3.2 A password containing `@ : / ? # % ' " \` and a space reaches the driver unchanged.
- R3.3 No log line, error message, exception text or test output from configuration, connection or bootstrap code contains a password, even when the driver's own exception text contains it.

## R4. Bootstrap (H02)
- R4.1 On an empty database it creates schema, roles, grants, tables and counters `A = 0`, `B = 0`, and exits 0.
- R4.2 A second run exits 0, creates nothing twice, and keeps counter values.
- R4.3 DDL is composed with `psycopg.sql`. No bound parameter appears inside a `DO` body or role statement.
- R4.4 Role passwords are applied without appearing in any statement text. They travel as bound parameters of `set_config` and are read inside the `DO` body with `current_setting`.
- R4.5 Passwords are set only for roles that the run creates.
- R4.6 All statements run in one transaction. A failure rolls back everything. Every step is transactional, so the README names no exception.
- R4.7 Roles and grants of E1 §4.6 are unchanged.

## R5. Packaging and deployment
- R5.1 Container images include `README.md`.
- R5.2 `compose.yaml` gives each service its own secret directory with role-named files.
- R5.3 The README lists the exact commands the Núcleo runs.

## Expected results (tests)
- Unit (N1): reader, per-process role, reserved-character passwords, no leaks, bootstrap statement shape, one transaction, connection kwargs. All fail at the test commit.
- Integration (Núcleo runs): empty-db bootstrap, rerun keeps counters, roles and privileges seen from an independent connection, synthetic passwords end to end, MCP initialize and tools listing with exactly three tools.
