# ADR 0002: Invariants are written against canonical provider records

Status: accepted (2026-11-29)

**Context.** RQ4 asks whether invariants transfer across provider APIs.

**Decision.** All emulators share one canonical store that emits
provider-independent records (`charge.succeeded`, `refund.succeeded`, ...)
with integer minor units and an `order_ref`. Native adapters translate
request, response, event and signature formats. Invariants never mention a
native event name.

**Consequences.** Transfer is a property of the design, measured by whether
invariant files need edits (target: none) and whether matched defects are
detected under every adapter. Native-format bugs (parsing a decimal string,
verifying a signature) remain inside the service and are caught through their
canonical consequences.
