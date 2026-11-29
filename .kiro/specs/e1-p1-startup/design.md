# E1-P1 Design

## config.py
- `load_config()`: unchanged contract. Required `HAP_DB_*` and `HAP_SECRET_DIR`; errors are `ValueError` naming the variable.
- `load_password(secret_dir, role)`: reads the file named `role` (no extension). Removes one trailing newline. Rejects role names that are not plain file names. Errors name the role and never the content.
- `load_startup_config(role)`: new. `load_config()` plus `load_password(.., role)`, so a process fails at start with a clear message.
- `validate_config()`: no longer requires any file (each process needs only its own).

## db.py
- `connection_params(config, role)`: new. Returns keyword arguments `host, port, dbname, user, password`.
- `get_connection_string` is removed. `get_connection` calls `psycopg.connect(**params, ...)`.
- Failures are logged without the driver's exception text; the raised `DatabaseError` has a fixed message.

## bootstrap
- `schema.role_password_guc(role)`: name of the transaction-local setting that carries a role's password.
- `schema.role_setup_statement(role)`: `sql.Composed` with a `DO` block. It creates the role if missing and, only then, sets its password from `current_setting(guc)`. Identifiers and literals are composed by `psycopg.sql`.
- `bootstrap()`: loads config; reads the four secret files; connects with keyword arguments as `HAP_BOOTSTRAP_USER`; in one transaction: `set_config(guc, password, true)` (bound) for each role, role DO blocks, then every schema statement wrapped in `sql.SQL`; commit, or rollback on error. Messages carry the exception class and SQLSTATE, not driver text.

## processes
`mcp_server`, `decide` and `observe` call `load_startup_config(role)` first and exit 1 with a message on `ValueError`. `mcp_server` now fails at start, not at the first tool call.

## deployment
- `compose.yaml`: bind-mounted read-only directories `${HAP_SECRETS_BASE}/<service>/` mounted at `/run/hap-secrets/<service>`; images copy `README.md`.
- `scripts/make_synthetic_secrets.py` generates, at run time, passwords with reserved characters into a directory. Output is git-ignored.
- A second cluster `db_synth` hosts the synthetic-password test, because roles are cluster-wide.
