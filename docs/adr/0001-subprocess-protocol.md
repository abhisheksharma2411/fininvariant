# ADR 0001: Run services in a subprocess behind a JSON-lines protocol

Status: accepted (2026-11-29)

**Context.** Tasks are written in Python and TypeScript. The evaluator must
inject provider faults and crashes at precise points and must read the
service's state without trusting the service to report it.

**Decision.** Each service runs in a child process through a small driver per
language. Provider calls are synchronous requests from the service to the
harness. The driver owns the database; every inbound message is one
transaction; the harness snapshots committed state directly. Crashes are
injected by answering a provider call with `crash`, after the provider has
applied the effect.

**Consequences.** One harness serves both languages and future ones. Process
start costs roughly 30-80 ms per scenario. POSIX `select` is used for
timeouts, so Windows is unsupported. A service cannot forge its snapshot,
though it can still write wrong data, which is the behaviour under test.
