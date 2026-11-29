# FinInvariant research protocol (pre-registration)

Version 1.0, frozen 2026-11-29 before any model-based experiment was run.
Changes after this date are appended to the amendment log at the end, with
the date, the reason and whether any test-split result had been seen.

## 1. Objective

Measure whether reusable, executable financial invariants, checked over
generated event histories against local provider emulators, (a) find
billing/payment defects that conventional tests miss and (b) make
AI-assisted repair more correct, when the counterexample is minimised and
the patch must pass acceptance gates.

Two kinds of claim are kept apart throughout:

* **instrument claims** need no language model: detection, transfer across
  provider emulators, monetary impact of seeded defects, gate behaviour on
  known-good and known-bad patches;
* **model claims** need paid model runs: repair success, plausible-but-incorrect
  patches, reliability across trials, ablations. None has been run. All model
  numbers in the paper stay `TBD` until the raw trajectories exist.

## 2. Research questions and hypotheses

Refined from the project brief after the literature review
(docs/literature_review.md). Each hypothesis is falsifiable and has a
pre-declared test.

**RQ1, detection.** On FinInvariant-Bench tasks, what fraction of seeded
defects is detected by each oracle, holding the generated scenarios fixed?

* Oracles: (O1) the task's public unit tests; (O2) an exception/crash oracle
  over the generated scenarios, i.e. property-based testing without financial
  invariants; (O3) invariant checking over the same scenarios; (O4) O3 plus
  metamorphic relations.
* H1: O3 detects more defects than O1 and than O2.
* Test: exact McNemar test on paired per-task detection outcomes (O3 vs O1,
  O3 vs O2), Holm correction over the two comparisons.
* Threat stated in advance: the public unit tests were written by the
  benchmark author, who knew the defect. O1 is therefore a *conventional-tests*
  baseline of known provenance, not an independent one. An independent arm
  (unit tests written by a coding agent from the requirement alone) is part
  of the paid experiments (E-M1).

**RQ2, counterexample information.** With model, harness, budget and task
fixed, does the information condition change the correct-patch rate?

* Conditions: `raw_log` (unshrunk scenario, raw trace, one-line verdict),
  `counterexample` (minimised scenario, timeline, expected/observed),
  `full` (counterexample + invariant spec + monetary impact + localised code
  slices + provider semantics + edit scope).
* H2a: `counterexample` > `raw_log`. H2b: `full` > `counterexample`.
* Test: per-task correct-patch rate over k trials; Wilcoxon signed-rank test
  across tasks on paired rate differences; clustered bootstrap 95% CI
  (10,000 resamples over tasks) for the mean difference; Holm over H2a, H2b.

**RQ3, plausible-but-incorrect patches and regressions.** Does gated,
specification-guided repair reduce patches that pass the visible checks but
fail hidden evaluation, and patches that break an invariant that held before?

* Arms: agent with public tests only (no gates) vs full FinInvariant loop.
* H3: the FinInvariant loop has a lower plausible-but-incorrect rate and a
  lower regression rate.
* Test: as RQ2, on the two rates.

**RQ4, provider transfer.** Do the same invariant files, unmodified, detect
semantically equivalent defects in services written against the Stripe-like,
Paddle-like and PayPal-like emulators?

* Measured: number of invariant files edited per provider (target 0);
  per-provider detection rate on matched defect classes with Wilson 95% CIs.
* H4 (descriptive, no significance test): every matched defect class that is
  detected for one provider is detected for the other two.
* Falsified by any matched class detected under one provider and missed under
  another; each such case is reported with its cause.

**RQ5, monetary loss.** Under the declared fault profile (duplicate, delayed,
missing and out-of-order events, ambiguous timeouts, crashes), what loss do
defects cause and how much does repair remove?

* Measured per task and arm: duplicate-charge count, overbilling,
  underbilling, revenue leakage, state-divergence duration, each per currency.
  Expected financial loss is defined in docs/metrics.md as an unweighted
  per-currency sum of named components over the evaluation scenario
  distribution; components are always published alongside it.
* H5 (model claim): repairs from the full loop leave lower expected loss than
  repairs from the unit-test-only arm. Test as RQ2.
* The starter-repository losses are an instrument measurement and are
  reported without a hypothesis.

**RQ6, reliability.** How stable are results across repeated trials, models,
harnesses, languages and task categories?

* Measured: pass@k (unbiased estimator of Chen et al. 2021) and pass^k
  (all of k trials succeed, as in tau-bench), per model x harness x language x
  category, with bootstrap CIs. Descriptive.

**RQ7, components.** Which framework components matter?

* Ablations of the full loop, one at a time: no shrinking (raw scenario),
  no localisation slices, no provider semantics, no fresh-scenario gate,
  no anti-cheating gate, no metamorphic relations, single iteration.
* Test: each ablation vs full, Wilcoxon signed-rank on per-task correct-patch
  rate, Holm over the family of ablations.

## 3. Variables

| Kind | Variable | Values |
|---|---|---|
| Independent | arm / condition | baselines 1-8 and ablations (section 5) |
| Independent | model | to be fixed before paid runs and recorded in run cards |
| Independent | harness | coding-agent CLI and version, recorded |
| Blocking | task | FinInvariant-Bench task id |
| Blocking | language | python, typescript |
| Blocking | provider | stripe_like, paddle_like, paypal_like |
| Dependent | detection | O1..O4 per task (binary) |
| Dependent | patch class | correct / plausible_incorrect / incorrect |
| Dependent | regression | binary |
| Dependent | monetary components | per currency, minor units |
| Dependent | cost | tokens, wall time, tool calls, repair iterations |

## 4. Controls

* Same model, harness version, system prompt, tool permissions, iteration
  budget and wall-clock limit across arms within a comparison. Framework
  improvement is the within-model difference; base-model improvement is the
  across-model difference within one arm. They are never pooled.
* Discovery seeds (0..39) and fresh-gate seeds (10,000..10,039) are the only
  scenarios visible to any repair loop. Final scoring uses evaluation seeds
  derived from a salt; for the test split the salt lives outside version
  control (docs/heldout_policy.md).
* The framework (prompts, gates, shrinker, localiser, invariant library) is
  developed on the dev split only. The test split is run once per arm
  configuration. Any re-run is logged with its reason.
* No language model judges any property that can be checked
  deterministically. In the current design no LLM judge is used at all.
* Every run records model id, harness version, system prompt, temperature or
  reasoning setting, budget, tool permissions, hardware, OS, repository
  commit, benchmark version, seeds, start/end time and the raw trajectory.

## 5. Arms

1. Coding agent alone (requirement + repository).
2. Agent + provider documentation excerpts (docs/provider_semantics.md).
3. Agent + provider-authored skill or plugin, where one exists for that provider.
4. Agent + conventional unit tests (public tests; iterate until green).
5. Property-based testing without repair (O2 detection only, no model).
6. Invariant checking without automated repair (O3 detection only, no model).
7. Counterexample-guided repair (`counterexample` condition, gates on).
8. Full FinInvariant (`full` condition, gates on).
9. Ablations of 8 (RQ7).

Arms 5 and 6 are instrument measurements and are run without paid APIs.

## 6. Sample size, trials, stopping

* Pilot: at least 30 validated tasks. Five independent trials per
  (task, arm, model). The trial count is fixed before running and is not
  increased after seeing results.
* With 30 paired tasks, the Wilcoxon test has reasonable power only for large
  effects. Pilot results are labelled preliminary; null results are reported
  as nulls with CIs, never as evidence of no effect.
* No optional stopping. A run that fails for infrastructure reasons (provider
  outage, harness crash) is retried once and both attempts are logged.

## 7. Statistics

* Unit of analysis: the task. Trials are nested within tasks.
* Binary paired detection: exact McNemar. Paired rates: Wilcoxon signed-rank.
  Intervals: clustered bootstrap over tasks, 10,000 resamples, percentile 95%.
* Effect sizes: risk difference with CI; matched-pairs rank-biserial r for
  Wilcoxon; odds ratio for McNemar.
* Multiple comparisons: Holm-Bonferroni within each RQ family, alpha 0.05.
* All analysis code is in `fininvariant/scoring/stats.py` and
  `experiments/scripts/`; figures are generated from saved results only.

## 8. Validity checks before any result is reported

* Every task's reference solution passes every applicable invariant on every
  evaluation scenario and passes its public tests (validated by
  `scripts/validate_tasks.py`, which also checks that the starter fails).
* Every result file records the commit and whether the inputs were dirty.
* Every number in the paper is regenerated from `experiments/processed/` and
  checked by `scripts/verify_claims.py`.

## 9. Ethics and data

Only synthetic data. No real payment provider, account, card or customer
record is used; all providers are local emulators. Generative-AI assistance in
building the benchmark is disclosed in docs/ai_use.md.

## Amendment log

| Date | Change | Reason | Test-split results seen? |
|---|---|---|---|
| 2026-11-29 | Initial version | | no |
| 2026-11-29 | RQ1 population stated: all pilot tasks (dev + test) is the primary analysis; per-split rates are descriptive. | The protocol said "FinInvariant-Bench tasks" without naming a split. `experiments/scripts/run_instrument.py`, committed (eaaee17) before any instrument run, already computed the all-task aggregate first; this entry records that reading. | yes: written after the first instrument run (aggregate only) |
| 2026-11-29 | Interpretation note for RQ1: O3 detection is guaranteed by task validity condition V1, which requires the starter to violate an expected invariant on the same evaluation seeds. H1 and its McNemar tests are reported as registered, but the O3 rate is not evidence of detection power. The informative quantities are O1 and O2, and the per-task fraction of evaluation scenarios that expose the defect. | Noticed when reading the first run's results (O3 = 30/30). Nothing in the analysis is changed; the note governs how the result is described. | yes |
| 2026-11-29 | Disclosure: the four ledger invariants and the Stripe-like `amount_disputed` field were written while building the ledger family, which is the test split. The test split is held out from repair-loop development (prompts, gates, shrinker, localiser), not from invariant authoring. | Section 4 says the framework is developed on the dev split only; for the invariant library that is not true of the ledger invariants. | yes (task validation only, before any instrument run) |
| 2026-11-29 | RQ5 impact attribution: within each scenario and (category, currency) cell, count the largest single invariant's impact instead of the sum over invariants (docs/metrics.md). | An adversarial review found the sum double-counts one error booked by several invariants (e.g. invoice tax and invoice total). A correction of a counting error, made after the results were read. | yes |
| 2026-11-29 | RQ4: report per-provider detection with Wilson intervals, as registered; remove the "invariant files edited per provider" count, which was a constant, not a measurement. Transfer through unchanged invariant files is guaranteed by the shared canonical store and is stated as such. | Same review. | yes |
| 2026-11-29 | Disclosures from the same review: generator fault triggers and task defects were designed together (exposure rates depend on it); task pay-py-008 enables disputes by a per-task generator override, without which it is not detected; the public tests are one suite per family. Nothing is re-run or re-tuned in response, to avoid fitting the benchmark to its results. | Same review. | yes |
