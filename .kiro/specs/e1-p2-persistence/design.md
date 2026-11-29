# E1-P2 Design

## db.py
`transaction(conn, isolation_level)`:
1. Requires `conn.info.transaction_status` to be idle, otherwise `DatabaseError`.
2. Sets `conn.isolation_level` (a `psycopg.IsolationLevel`) before any statement. No `SET TRANSACTION` text, no `conn.transaction()` block.
3. Yields. On any exception: rollback (skipped if the connection is broken), re-raise (`psycopg.Error` becomes `DatabaseError`).
4. On normal exit: `conn.commit()`. If commit raises:
   - connection closed or broken, or the error carries no SQLSTATE: `IndeterminateError` (commit result unknown);
   - otherwise: rollback and `RolledBackError`.
`hap.errors.RolledBackError` is new. `sanitize_error` maps it to a fixed text without details.

## executor.py
`Jsonb(params)` in the request insert; `Jsonb(result)` in the result update. Nothing else changes (H05 to H09 untouched). Rejections still raise, so the transaction rolls back; recording rejections is H06.

## mcp_server/tools.py
Each handler computes its response inside `with get_connection / transaction`, and returns it after both contexts have exited, that is after the commit. `IndeterminateError` and `RolledBackError` produce a reply built by `build_rejection(..., outcome=..., status="unknown")`; the indeterminate reason tells the caller to use `get_request`. `build_rejection` gains an optional `outcome` argument (default `rejected`).

## decide/main.py
The decision is computed inside the transaction and stored in local variables. Messages and the JSON reply are printed after the transaction has committed. Paths that previously returned from inside the block now set a message and leave the block normally (the expiry update is still committed, as before).

## Tests
- Unit: `tests/unit/test_persistence.py` with a recording fake connection injected by patching `psycopg.connect`; real `hap.db`, `hap.executor`, `hap.mcp_server.tools`, `hap.decide.main` run.
- Integration: `tests/integration/test_conformance_basic.py` is replaced. `tests/support.py` gains an MCP client helper and `run_module(..., args=...)`.
- Request state is read through a new `hap_agent` connection (read-only on `requests`), because `hap_observer` has no grant on `hap.requests`; counters through a new `hap_observer` connection. Roles are unchanged (§5).
