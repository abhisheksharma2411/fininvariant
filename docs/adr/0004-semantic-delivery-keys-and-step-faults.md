# ADR 0004: Address faults and deliveries by meaning, not position

Status: accepted (2026-11-29)

**Decision.** Faults target "the n-th provider call while handling step k".
Webhook delivery plans are keyed by `<canonical type>@<order_ref>#<n>`.

**Consequences.** Removing a step during shrinking does not silently
re-target every later fault or plan, so shrinking converges and minimal
counterexamples read naturally ("the first charge webhook for acct_b/o1 was
never delivered").
