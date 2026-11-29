# Reviewer brief: FinInvariant v0.1.0.dev0

A short guide for an independent reviewer. Repository:
https://github.com/abhisheksharma2411/fininvariant

## What it is

A framework and pilot benchmark for testing billing and payment code against
financial invariants (no duplicate charge, refunds within captured amount,
invoice conservation, ledger balance, idempotent webhooks, and so on). Invariants
are YAML, checked deterministically over event histories generated against
local Stripe-like, Paddle-like and PayPal-like emulators with injected faults
(ambiguous timeouts, crashes after a provider call, duplicated, delayed,
missing and forged webhooks). Failures shrink to minimal counterexamples and
feed a gated repair loop.

## What has been done, and what has not

| Item | State |
|---|---|
| Framework, 35 invariants, 3 emulators, Python and TypeScript drivers | built, 69 tests, CI green |
| Pilot benchmark: 30 tasks (23 public dev, 7 held-out test), one seeded defect each | built, all pass validity checks V1-V3 |
| Instrument measurements (no model): RQ1 detection, RQ4 transfer, RQ5 starter impact | run, results committed |
| Model-based repair experiments (RQ2, RQ3, RQ6, RQ7) | **not run**; cost estimate in `docs/cost_estimate.md` |
| Paper (`paper/`, IEEEtran, 5 pages) | instrument sections filled; model tables `TBD` |
| Archival release / DOI | none |

## Results, with the caveats that matter

- **Invariants detect 30/30 defects, by construction**: a task is admitted
  only if its starter violates an expected invariant on the evaluation
  histories. This is not evidence of detection power.
- **Public tests fail on 5/30 starters.** There is one suite per family,
  written by the author with the defects known; at least one failure is
  incidental.
- **A crash-only oracle detects 0/30.** Every defect is a silent logic
  mutation; this is a property of the benchmark, not a measurement of
  property-based testing.
- **RQ4**: each matched defect class is detected under all three emulators.
  Transfer is guaranteed by a shared canonical store; the cross-provider
  differences in exposure are not attributable to the emulators, because the
  matched starters carry different mutations.
- **RQ5**: starter monetary impact per category and currency, each
  scenario's error counted once per category; amounts come from generated
  prices and are only relatively meaningful.

## Known weaknesses (please weigh them)

1. Single author; defects are authored mutations; benchmark built with
   Claude Code assistance (`docs/ai_use.md`).
2. Generators and defects were designed together; one task depends on a
   per-task generator setting (pay-py-008).
3. The test split (7 TypeScript ledger tasks, one emulator) is held out from
   repair-loop development, not from invariant or emulator authoring.
4. Reference solutions are private for every split, so third parties cannot
   re-run task validation or the crash-only oracle; their hashes are
   committed in `benchmark/test_metadata/commitments.json`.
5. Several analysis decisions were amended after results were read; all are
   in the amendment log at the end of `docs/research_protocol.md`.
6. The paper's title names repair, which has not been evaluated with any
   model.

## How to check it

```bash
make setup && make check      # tests, lint, types
make smoke                    # spec validation + end-to-end demo
python scripts/verify_claims.py   # every paper number regenerated from committed results
```

Raw and processed results with provenance (commit, dirty inputs, private-input
digest): `experiments/raw/`, `experiments/processed/`; run card:
`experiments/run_cards/instrument-2026-11-29.md`. An adversarial review
already found and led to the fixes listed in the protocol amendment log.

## Questions we would most like answered

- Is the RQ1 design (O1/O2 baselines against a construction-guaranteed O3)
  worth keeping, or should RQ1 be replaced by mutation analysis against
  independently written tests?
- Are the emulator semantics in `docs/provider_semantics.md` faithful enough
  for the claims made?
- Would you trust the planned model experiments under the protocol as
  written?
