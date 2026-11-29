# E1-P6 Requirements: public contract (H10, H11) and BOM transport (H12)

Work order `GF-01-E1-P6` v1, the last package of the sequence. Base: tag `e1-p5-close` = `f8258b258f184999da8025c34851aa00db5cc7e7`. `e1-p3-close` (`0000e50`) and `e1-p4-close` (`8e8e34a`) are unchanged. E1-P4 and E1-P5 are not yet validated; defects found in them are reported, not fixed. Inputs: 33, 40, 42, 43, 47, 52, 53, 54 and `48_DATA-CONTRACT-EXTRACT.md` (the data contract; nothing else from the inbox shapes this package). Out of scope: H09, H13 to H17, roles, catalog, statuses.

## H10, closed input (C-14)
- R1 The whole argument object of each tool is validated against its published schema before any dispatch: unknown keys, missing required keys and wrong types are rejected. Catalog parameters are then validated as before.
- R2 A rejected input creates no request and has no effect. It is recorded as an orphan invocation (E1-P4 convention: a generated UUID with the offered operation name or the tool name; a malformed request id under the nil UUID). The reply is a rejection (`invalid input`, or `invalid request id` for a malformed id).
- R3 The published schemas and the enforced schemas are the same objects (`TOOL_SCHEMAS`).

## H11, one public reply shape (C-17, DN-38)
- R4 Every reply of the three tools, and every object `hap.decide` prints, has exactly nine fields: `request_id, operation, params, status, created_at, expires_at, result, outcome, reason`. A field that does not apply is `null`; never `""`, never invented, never omitted.
- R5 `status` is one of the six request statuses or `null`; `"rejected"` is never a status. With no request (unknown or malformed id, invalid input, rolled-back creation) `status` is `null`.
- R6 `request_id`: an unknown but well-formed id is echoed; a malformed id gives `null` and is not echoed; a rolled-back creation gives `null` (DN-32); an indeterminate creation gives the pre-generated id.
- R7 `reason` is `null` on success, otherwise one of: `not approved`, `denied`, `expired`, `failed`, `request not found`, `invalid request id`, `invalid input`, `rolled back`, `rolled back; invocation not recorded`, `indeterminate: read the request with get_request`, `unavailable`. No other text reaches the agent.
- R8 Configuration and startup failures inside a tool call reply `outcome = rejected`, `reason = unavailable`. The diagnostic goes to the server's stderr log by exception type only: never the message, a path or an environment value.
- R9 `hap.decide` prints one object of this shape: stdout and exit 0 for a recorded decision, stderr and exit 1 otherwise, including usage, invalid id, configuration, database and rejection paths. Function reasons map to the closed list: `request not found` stays; `expired` stays; `not pending` becomes the request's status when that is `denied`, `failed` or `expired`, otherwise `invalid input` (the list has no better value; raised as a question).
- R10 One function (`hap.models.build_reply`) builds every reply and refuses a reason, a status or an empty string outside the contract.

## H12, BOM in the real transport (C-18)
- R11 `hap.bom` stands in front of the SDK's stdio reader. One leading UTF-8 BOM is removed and the rest is passed through unchanged. A second BOM, bytes other than a BOM, whitespace or `{` before the first message, or junk right after the single BOM end the session before any request is processed: exit non-zero and a diagnostic on stderr.
- R12 The unit tests import the real `hap.bom`; the copy in the test file is deleted.

## Expected results
Unit (N1, executed): schema enforcement per tool; nine-field replies on every path, closed reasons, no `rejected` status; configuration error with a synthetic marker in its message and in a fake path never reaches the reply or the stderr log; `hap.decide` shapes; BOM unit tests through `hap.bom`, including a test of `main()` that reads the stream the SDK would see. Integration (written, not run by the builder): C-13, C-14, C-17, C-17 shape, C-18 with raw bytes.

## Interpretation to confirm
The order says to start the server with a configuration error and call a tool. Startup configuration errors still make the process exit (E1-P1 contract). The integration test therefore uses a configuration value that passes startup and fails inside the call: an unresolvable `HAP_DB_HOST` containing a marker. The unit test patches the per-call configuration load to raise with a marker.
