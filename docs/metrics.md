# Metrics

Every metric is computed deterministically by `fininvariant/scoring/` from
saved traces and check results. Monetary metrics are integers in minor units
and are never summed across currencies.

| Metric | Definition |
|---|---|
| Strict all-invariant pass | every applicable invariant holds on every evaluation scenario, no protocol failure, and the public tests pass |
| Per-invariant pass rate | scenarios where the invariant held / scenarios where it was checked |
| Task completion rate | tasks with strict pass / tasks |
| Fault-localisation success | the candidate patch (or the top-k localised slices) touches the function named in the private fault metadata |
| Repair success | the loop accepted a patch (all six gates) |
| Correct patch | strict pass on evaluation seeds and clean anti-cheating report |
| Plausible-but-incorrect | passes the checks visible during repair (public tests, triggering counterexample) but is not correct |
| Regression | an invariant that held on the starter over evaluation seeds fails on the candidate |
| Mutation score | killed mutants / non-equivalent mutants of the reference solution, per oracle |
| Duplicate-charge count | sum over scenarios of (successful charges per order - 1) |
| Overbilling / underbilling / revenue leakage | sum of violation impacts with that category, per currency |
| State-divergence amount | per currency, the amount on which provider and local records disagree (impact category `state_divergence`); reported separately, not part of EFL |
| State-divergence duration | simulated seconds during which a cross-system (local vs provider) invariant was false |
| Expected financial loss (EFL) | per currency, mean over evaluation scenarios of (duplicate_charge + overbilling + underbilling + revenue_leakage) impacts; equal weights; components published next to it |
| Cost | input/output tokens, wall time, tool calls, repair iterations, recorded by the agent adapter |
| pass@k | 1 - C(n-c, k)/C(n, k) (Chen et al. 2021), n trials, c successes |
| pass^k | C(c, k)/C(n, k): probability that k sampled trials all succeed (tau-bench) |

EFL counts underbilling and leakage as losses to the merchant and
overbilling and duplicates as losses to the customer. Both are harms; the
components let a reader re-weight them.

**Attribution.** One error can violate several invariants (a wrong tax also
makes the total wrong), and each invariant books its own impact. Within one
scenario and one (category, currency) cell, impacts are counted once: the
largest single invariant's amount is kept (`EvalReport.impacts_once`). This
is a lower bound when different invariants book genuinely different errors.
The plain sum over invariants (`EvalReport.impacts`) is still recorded in raw
results for comparison but is not reported. Across categories, the same money
can still appear twice (for example as a duplicate charge and as
overbilling), so EFL, which adds four categories, can double-count across
them; it is always published with its components.
