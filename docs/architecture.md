# Architecture

```
benchmark/invariants/*.yaml ──► spec.loader (JSON Schema + semantic checks)
                                     │
generators.scenarios(seed) ──► runtime.harness ◄──► providers.adapters (Stripe/Paddle/PayPal-like)
        ▲                          │   ▲
        │                          ▼   │ JSON-lines protocol
   generators.shrink         service subprocess (py_driver / ts_driver) ── task repo
        ▲                          │
        │                          ▼
 verification.counterexample ◄── trace (canonical records + snapshots)
        │                          │
        ▼                          ▼
 repair.package ──► agent ──► repair.loop gates ──► scoring.score (evaluation seeds)
                                   │
                         repair.anticheat (diff checks)
```

| Package | Responsibility |
|---|---|
| `fininvariant/money.py` | integer minor units, ISO 4217 exponents, explicit rounding, allocation |
| `fininvariant/spec/` | DSL schema, expression language, loader |
| `fininvariant/reference_model/` | invoicing, calendar, proration, payments, ledger, named models |
| `fininvariant/providers/` | canonical provider store, three native adapters |
| `fininvariant/runtime/` | drivers, process control, discrete-event harness |
| `fininvariant/generators/` | seeded scenarios, metamorphic transforms, ddmin shrinker |
| `fininvariant/verification/` | checker, evaluation, counterexamples |
| `fininvariant/repair/` | localisation, packages, agents, gates, anti-cheating |
| `fininvariant/scoring/` | final scoring, statistics |
| `fininvariant/tasks.py` | task manifests, seeds, public tests |

Decisions are recorded in `docs/adr/`.
