# E1-P2 Requirements: durable persistence (H03, H04)

Work order `GF-01-E1-P2`, starting at `b0e603a`. Out of scope: H05 to H17, `compose.yaml`, the secret contract, `tests/synthetic/`.

## Findings
- H04: `params` and `result` are Python dicts passed to the cursor with no JSONB adaptation (`create_request`, and the result write in `execute_request`). PostgreSQL writes fail with `cannot adapt type 'dict'`.
- H03: `SET TRANSACTION` starts an implicit outer transaction before `conn.transaction()`. The inner context only releases a savepoint and `get_connection` closes the connection without commit. Replies can describe state that no other connection ever sees. `hap.decide` prints before leaving its transaction context.

## Requirements
- R1 `params` and `result` are written as JSONB (`psycopg.types.json.Jsonb`) at both write points. Types, keys and values read from another session equal what was written.
- R2 Each operation (create, read, decide, execute) has one owner of the outer transaction. The isolation level is set before the transaction begins. No `SET TRANSACTION` statement is issued. The owner commits explicitly.
- R3 The MCP tool reply and the `hap.decide` output are produced only after the commit succeeded.
- R4 If the commit fails, the reply is never a success:
  - connection lost or other failure that leaves the commit result unknown: `outcome = indeterminate`, status not claimed, and the reply tells the caller to read the request with `get_request`;
  - the database reports an error at commit (for example SQLSTATE 40001): the transaction is rolled back, `outcome = rolled_back`, status not claimed.
- R5 Statuses, outcomes (E1 §4.4), tool names, CLI commands, roles and catalog are unchanged.

## Expected results
Unit (N1, fake connection recording what the real `hap` code sends):
- U1 `create_request` passes `Jsonb(params)`; `execute_request` passes `Jsonb(result)`.
- U2 For create, read, execute and decide: the isolation level is set on the connection before any statement; no statement starts with `SET`; there is exactly one commit, after the last statement; no commit on error paths that raise.
- U3 A commit failure produces no success reply from any tool and no success output from `hap.decide`; outcome is `indeterminate` or `rolled_back` as in R4.
- U4 `hap.decide` prints nothing before the commit succeeds.

Integration (written, not run by the builder; the Núcleo runs them). They use only `python -m hap.mcp_server` over stdio and `python -m hap.decide`, and observe through connections opened after the producing process exited, as a role different from `hap_executor` (the producing role):
- C-01, C-02, C-03, C-04 and JSONB, as in the work order table, each with a positive control (an approved request adds exactly one unit in the same run).
