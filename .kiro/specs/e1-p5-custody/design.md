# E1-P5 Design

## Database objects (bootstrap, one transaction)
Order: owner role statement, login role statements (four, each with its `set_config` password), schema statements, `CREATE_DECIDE_FUNCTION`, grants.
- `schema.owner_role_statement()`: `DO` block built with `psycopg.sql`, creates `hap_decision_owner` NOLOGIN if missing.
- `schema.LOGIN_ROLES` gains `hap_decider`.
- `schema.CREATE_DECIDE_FUNCTION`: `CREATE OR REPLACE FUNCTION hap.decide_request(...)` as in the requirements.
- `GRANT_PERMISSIONS`: executor on approvals is `SELECT, UPDATE`; `REVOKE INSERT ON hap.approvals FROM hap_executor`; owner gets `USAGE` on schema, `SELECT, UPDATE` on requests, `INSERT` on approvals; `ALTER FUNCTION ... OWNER TO hap_decision_owner`; `REVOKE ALL ON FUNCTION ... FROM PUBLIC`; `GRANT EXECUTE ... TO hap_decider`; `GRANT USAGE ON SCHEMA hap TO hap_decider`.
- `ALTER FUNCTION ... OWNER` requires a superuser (or suitable membership) as bootstrap user. This is the declared bootstrap/administration exception.

## CLI
`hap.decide` calls `load_startup_config("hap_decider")`, opens `get_connection(config, "hap_decider")` and runs `SELECT hap.decide_request(%s, %s) AS decision` inside `transaction()`. It prints after the commit. Failure classification from E1-P4 applies.

## Tests
- Unit: `tests/unit/test_custody.py`; existing unit tests that encoded the old decide path or the old creation-rollback reply are updated in the failing-tests commit and listed in the report.
- Integration: `tests/integration/test_custody.py`; helpers read the decision secret from the `decide` directory; `tests/support.py` expected privileges include `hap_decider` and the executor's reduced approvals privileges.
- Role checks are actual attempts by the restricted role (privilege errors observed), plus catalog reads where the order asks for the "only login that can write" statement.

## Deployment
`compose.yaml` mounts `${HAP_SECRETS_BASE}/decide` for the tests service. `scripts/make_synthetic_secrets.py` also writes `hap_decider` (the synthetic suite's role check now includes it). `compose.synthetic.yaml` and `tests/synthetic/` are untouched.
