# ADR 0003: Quantify "no duplicate charge" over the order, not the idempotency key

Status: accepted (2026-11-29)

**Context.** The brief's example quantifies over `idempotency_key`. The most
common duplicate-charge defect mints a fresh key per retry, which yields
distinct keys and passes a key-quantified check.

**Decision.** `no_duplicate_charge` quantifies over `order_ref`
(tenant/order). The DSL still accepts any field, and the brief's sibling
`count`/`lte` syntax is accepted by normalisation.

**Consequences.** The invariant catches the defect class that motivated it.
Services must carry the order identity to the provider (metadata, custom
data or custom id), which all three provider families support.
