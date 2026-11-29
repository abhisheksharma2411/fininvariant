# STATUS

Last updated: 2026-11-29. Read this first when resuming.

## Current milestone

**M0 done, M1 done, M2 in progress** (pilot benchmark tasks not yet built).

## Completed

* M0 research foundation
  * `docs/literature_review.md` (76 verified references, 11 unverified and
    excluded), `docs/related_work_matrix.csv` (24 rows),
    `docs/citation_verification.csv`, `paper/references.bib`. Spot-checked
    by hand: Alipay-PIBench (arXiv:2607.14573), APIFlow-Bench
    (arXiv:2608.29128), the stripe/ai benchmarks directory.
  * `docs/research_protocol.md` (pre-registered RQ1-RQ7, hypotheses, tests).
  * `docs/provider_semantics.md` + `docs/provider_semantics_sources.md`
    (31 provider claims checked against official docs: 24 confirmed,
    6 partial, 1 contradicted; corrections applied to the emulators).
  * Architecture doc and ADRs 0001-0006; metrics, service contract,
    held-out policy, AI-use disclosure.
  * Repository scaffold, licenses (Apache-2.0 code, CC BY 4.0 data),
    CITATION.cff, codemeta.json, .zenodo.json, SECURITY, CONTRIBUTING,
    Code of Conduct, Makefile, Dockerfile, pinned lockfile, CI workflow.
* M1 executable pilot
  * Invariant DSL v1 (JSON Schema + semantic validation + closed expression
    language), 35 invariants in `benchmark/invariants/`.
  * Reference model: money, invoicing, calendar, proration, payments, ledger.
  * Provider emulators: Stripe-like, Paddle-like, PayPal-like.
  * Discrete-event harness, Python and TypeScript drivers, crash injection.
  * Seeded checkout-scenario generator, two metamorphic transforms, ddmin shrinker.
  * Checker, evaluator, counterexample rendering (JSON + Markdown).
  * Repair: lexical localisation, three information conditions, agents
    (null, patch, external command), six acceptance gates, anti-cheating checks.
  * Scoring on evaluation seeds; patch classification.
  * End-to-end demo (`fininvariant demo`) on `examples/demo-checkout`.

## Reproduce

```bash
make setup     # .venv with requirements-dev.lock
make check     # ruff format/check, mypy, pytest with coverage
make smoke     # validate + demo
docker build -t fininvariant . && docker run --rm fininvariant
```

## Test status

53 tests pass locally (Python 3.12.13, Node 22/25); ruff and mypy clean.
The demo passes locally and in the container.

## Known problems

* Only one generator family (`checkout`) exists. Invoice, subscription and
  ledger invariants are specified and unit-tested but have no generator or
  service yet, so they are not exercised end to end.
* The TypeScript driver is written but not yet exercised by a TypeScript task.
* Fault-localisation success needs private fault metadata per task (not built).
* Mutation score is defined (docs/metrics.md) but no mutation runner exists yet.

## Research limitations (to carry into the paper)

* Benchmark defects, services and public tests are authored with the help of
  Claude (claude-opus-5-5); contamination and author-knowledge threats.
* Emulators simplify provider behaviour (docs/provider_semantics.md).
* The invariant library and generators are designed by the same author as the
  tasks; detection results (RQ1) are an upper bound on what a third party's
  invariants would find.

## Next actions

1. Build generator families: `invoicing`, `subscriptions`, `ledger`.
2. Build service families (private bases) and author >= 30 tasks across
   Python and TypeScript; `scripts/validate_tasks.py` must show every starter
   failing and every reference passing.
3. Run the instrument experiments (RQ1 detection, RQ4 transfer, RQ5 starter
   loss) with `make bench`; commit raw results.
4. Fill the paper's instrument sections from generated tables.
5. Estimate paid-run cost and ask before any paid model run.
