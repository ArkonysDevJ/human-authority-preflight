# Working Rules for E1 (from Work Order §1 and §7)

## Role and boundaries
- Build only. Do not verify for acceptance. Never close the order.
- Run under an untrusted account (design fact, not accusation).

## Prohibited actions
- Do not use Docker
- Do not read or search outside the workspace except `C:\ProgramData\HapInbox`
- Do not look for credentials, keys or `.env` files
- Do not install anything outside the user profile
- Do not configure any MCP server in the workspace
- Do not push to any remote
- Do not reuse code from any other project, including earlier Ghostface prototypes

## When blocked
If something blocks you (missing tool, contradiction, unsatisfiable rule):
- Stop immediately
- Write a short report starting with `[BLOCKED]`
- State: the condition, what you tried, options you see
- Do not work around it

## Languages
- Code, comments, tests, docs, commit messages: English
- Reports to the Núcleo: English

## Way of working (§7)
1. Spec first. Commit the spec (requirements, design, tasks) before any implementation.
2. Work on a single branch named `main`.
3. Small commits with clear messages.
4. Never rewrite published history once a bundle has been delivered.
5. N1 commands run in workspace without Docker: pytest, ruff, mypy.
6. Do not run integration tests yourself (no Docker).
7. Keep dependencies minimal and pinned.
8. Prefer the standard library.

## Git history order
1. Spec commit (requirements, design, tasks)
2. Failing tests commit
3. Implementation commits
Keep this order visible in Git history.
