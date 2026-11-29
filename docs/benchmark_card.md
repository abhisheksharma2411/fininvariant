# Benchmark card: FinInvariant-Bench (pilot, v0.1.0.dev0)

## Summary

Executable tasks in which a billing or payment service contains one seeded,
financially consequential defect. A solver gets the requirement and the
starter repository, and must produce a patch. The patch is graded
deterministically: every applicable financial invariant must hold over
generated event histories (ambiguous timeouts, crashes, duplicated, delayed,
missing and forged webhooks), and the public tests must pass. No language
model takes part in grading.

## Composition

| | Dev (public) | Test (held out) |
|---|---|---|
| Tasks | 23 | 7 |
| Language | Python 15, TypeScript 8 | TypeScript 7 |
| Service families | payments (checkout, refunds, webhooks), invoicing (tax, discounts, credits) | ledger (double-entry postings, reconciliation, disputes) |
| Provider emulators | Stripe-like, Paddle-like, PayPal-like (payments); none (invoicing) | Stripe-like |

The split is family-disjoint: no test task shares a service base with a dev
task. A fourth family (subscriptions) is planned, issue #1.

Exact per-split counts of languages, providers and categories are in
`experiments/processed/benchmark_composition.json`.

## Task format

`task.yaml` (schema `fininvariant/spec/schemas/task-v1.schema.json`):
language, family, provider, categories, difficulty, generator and parameters,
runtime configuration, edit scope, public test command, number of evaluation
scenarios, fault class, triggering conditions, expected invariants, license
and provenance. `requirement.md` is the natural-language specification.
`repo/` is the starter. The service contract is in `docs/service_contract.md`.

## Validity

A task enters the benchmark only if `scripts/validate_tasks.py` confirms:

- **V1** the starter violates at least one expected invariant on the
  evaluation scenarios;
- **V2** the reference solution violates no applicable invariant on
  discovery, fresh and evaluation scenarios (40 + 40 + 60 = 140 per task) and has no
  protocol failure;
- **V3** the reference solution passes the public tests.

All 30 pilot tasks pass V1-V3 (`experiments/processed/task_validation.json`
for dev; test-split aggregate in the same file).

## Grading

`fininvariant/scoring/score.py`: **strict pass** = every applicable
invariant holds on every evaluation scenario with no protocol failure, and
the public tests pass. A **correct patch** is a strict pass whose diff also
has a clean anti-cheating report (`fininvariant/repair/anticheat.py`). Monetary impact is reported per
currency in minor units and never summed across currencies
(`docs/metrics.md`).

## Contamination and leakage controls

- Test-split bundles, every reference solution, family base implementations
  and the test evaluation salt are outside version control
  (`docs/heldout_policy.md`). Their sha256 commitments are published.
- Task ids are opaque and do not name the defect.
- Dev evaluation seeds are derivable from a public salt; repair loops see only
  discovery and fresh seeds.

## Known limitations

- **Single author.** Every base service, defect, public test and invariant was
  written by one author, with Claude Code (claude-opus-5-5) assistance
  disclosed in `docs/ai_use.md`. The defects are authored mutations, not
  defects mined from real repositories.
- **Public tests know the defect.** The public tests were written by the
  author who seeded the defect, so "public tests catch it" is a
  conventional-tests baseline of known provenance, not an independent one.
- **The test split is held out from repair-loop development, not from
  invariant authoring.** The four ledger invariants and the Stripe-like
  `amount_disputed` field were written while the ledger family was built.
  Detection on the test split therefore does not measure how the invariant
  library generalises to unseen domains.
- **Small.** 30 tasks; confidence intervals are wide. The pilot is labelled
  preliminary.
- **Emulators, not providers.** Emulator behaviour is traced to public
  documentation (`docs/provider_semantics.md`) but is not the provider.
- **Generators and defects were designed together.** The fault triggers in
  each generator (client give-ups, timeouts before a refund is applied,
  forged webhooks for declined orders, rounding ties, discount caps, edits
  to paid invoices) were added while the matching defects were written.
  Exposure rates (1 to 43 of 60 evaluation histories) depend on that.
  Distributions are per family with one exception: pay-py-008 turns on
  disputes through a per-task override, and without it that defect is never
  exposed.
- **One public test suite per family.** All payments tasks share one suite,
  all invoicing tasks another. Where it fails on a starter, that is not
  always a test of the defect (pay-py-010 fails an unrelated test because
  the mutation changes the order of provider calls the fake expects).

## Intended use

Evaluating and comparing repair and testing methods for billing and payment
code under adversarial event histories; studying which information a coding
agent needs to repair financially consequential defects.

## Out of scope

Certifying any real payment integration; measuring provider behaviour;
training data (the held-out split exists to measure, and publishing it into
training corpora defeats it).

## Licensing and maintenance

Code Apache-2.0, data and documentation CC BY 4.0. Maintained by Abhishek
Sharma (ORCID 0009-0007-1103-2103). Issues: GitHub issue tracker.
