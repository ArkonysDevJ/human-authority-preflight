# E1-P6 Design

## models.py
`build_reply(outcome, *, request_id, operation, params, status, created_at, expires_at, result, reason)` returns the nine-field dict and validates status, reason and non-empty strings. `REASONS` is the closed list. `build_response` and `build_rejection` call it. `build_rejection(reason, request_id=None, outcome="rejected", status=None)` no longer takes or echoes an operation or params.

## tools.py
- `TOOL_SCHEMAS = {name: schema}`; `REQUEST_OPERATION_SCHEMA` and the other two names point at the same objects; `main.list_tools()` publishes `TOOL_SCHEMAS[name]`.
- `handle_tool_call(config, name, arguments)` validates `arguments` with `jsonschema` against `TOOL_SCHEMAS[name]`, then dispatches. Invalid input: one transaction that records an orphan row and returns `invalid input`. A malformed `request_id` string keeps the nil-UUID orphan record and replies `invalid request id` with `request_id: null`. An unknown tool name replies `invalid input` without a record (no valid tool to attribute it to).
- Every failure path maps its reason to the closed list (`unavailable` for anything else).

## main.py (server)
`call_tool` loads the configuration per call; on any exception it logs the exception type to stderr and replies `rejected` / `unavailable`. `main()` reads the stdin head through `hap.bom.checked_text_stream` before starting the SDK and passes the resulting stream to `stdio_server(stdin=...)`. On a failed check it prints a diagnostic and returns 1 without starting the server.

## bom.py
`strip_bom` keeps its contract and also rejects junk right after the single BOM. `checked_text_stream(binary)` reads at most four head bytes (enough to see a BOM plus one more byte), validates them with `strip_bom`, and returns a UTF-8 `TextIOWrapper` over the remaining head plus the rest of the source (`read1`), unchanged.

## decide/main.py
All printed objects are built by `build_reply`. Reason mapping as in R9.

## Tests
`tests/unit/test_public_contract.py`, `tests/unit/test_bom.py` (real import, new cases), `tests/unit/test_models.py` (updated to the new shape), `tests/integration/test_public_contract.py` (bytes written by the test; the SDK client is not used for C-18).
