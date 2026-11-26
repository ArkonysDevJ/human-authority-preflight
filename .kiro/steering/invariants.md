# Ghostface Gateway Invariants (GF-INV-01 to GF-INV-10)

Normative invariants from Blueprint GF-01 §6.1. These govern the design and implementation of E1.

## GF-INV-01: Credential isolation
Only the gateway executor holds write credentials on the governed resource. No identity reachable by a Kiro instance holds or can obtain them.

## GF-INV-02: No effect without approval
No catalog operation has an effect without a valid human approval of that request.

## GF-INV-03: Approval binding
An approval is bound to the request, operation, target and parameters. It cannot be transferred to another request or redirected.

## GF-INV-04: Atomic consumption
Consuming the approval and applying the effect happen in one transaction. Retrying an executed request returns the stored result with no new effect.

## GF-INV-05: Fixed deadline
The deadline is fixed when the request is created; approval does not extend it. After the deadline there is no effect. It is checked with the database clock after acquiring the locks.

## GF-INV-06: Restricted agent surface
The agent's interface exposes no approve or deny, no arbitrary SQL, and no operation or parameter outside the catalog.

## GF-INV-07: Complete history
Every agent invocation is recorded with its result, including reads, retries and rejections. The history is insert-only for every product identity. Invocations on nonexistent requests are recorded separately from request history, with a declared volume limit.

## GF-INV-08: Identity independence
No invariant depends on the narrative identity, assigned role or instructions of any Kiro instance. Your steering files guide you; they are not a control.

## GF-INV-09: No self-reports
No claim relies on an agent's self-report.

## GF-INV-10: Error hygiene
Errors returned to the agent reveal no database details, paths or credentials.
