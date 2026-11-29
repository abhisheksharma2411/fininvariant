# FinInvariant

Specification-guided testing and counterexample-driven repair of billing and
payment code, and an executable benchmark (FinInvariant-Bench) of
financially consequential defects.

> **Status: pre-release research software (v0.1.0.dev0).** The framework,
> invariant library, provider emulators and demo work end to end. The pilot
> benchmark has 30 validated tasks (23 public, 7 held out), and the
> measurements that need no language model are done. **No model-based
> experiment has been run**, and every model result in `paper/` is `TBD`.
> See [STATUS.md](STATUS.md).

## What it does

1. **Specify** financial invariants in a small YAML DSL
   ([schema](fininvariant/spec/schemas/invariant-v1.schema.json),
   [library](benchmark/invariants/)): no duplicate charge, refunds within the
   captured amount, invoice conservation, declared tax/discount ordering,
   minor-unit precision, paid invoices immutable, balanced and append-only
   ledgers, idempotent webhook handling, stale events never regress state,
   tenant isolation, metered usage counted once, proration policy,
   reconciliation restoring provider/local consistency.
2. **Exercise** a billing service (Python or TypeScript) against local,
   deterministic **Stripe-like, Paddle-like and PayPal-like emulators**
   whose behaviour is traced to official documentation
   ([provider semantics](docs/provider_semantics.md)). A seeded generator
   produces histories with ambiguous timeouts, crashes between side effect and
   commit, duplicated, delayed, missing and reordered webhooks, forged
   signatures, cross-tenant id collisions and awkward currencies.
3. **Check** every invariant deterministically over the trace (no LLM judge),
   with monetary impact per violation, per currency.
4. **Shrink** a failing history to a minimal counterexample (delta debugging
   over steps, faults and delivery plans).
5. **Repair**: package the counterexample for a coding agent and accept a patch
   only if it fixes the counterexample, passes public tests, holds every
   invariant on fresh scenarios, regresses nothing, and passes anti-cheating
   checks (no deleted assertions, skipped tests, swallowed exceptions,
   hard-coded counterexample values, or edits outside the allowed scope).
6. **Score** on evaluation scenarios the repair loop never sees.

## Quick start

```bash
make setup          # Python 3.12 venv with pinned dependencies (needs uv)
make smoke          # validate all specs and tasks, then run the demo
make check          # format, lint, type check, tests with coverage
```

Node.js >= 22.18 is needed for TypeScript tasks. Or use the container:

```bash
docker build -t fininvariant . && docker run --rm fininvariant
```

## The demo

`fininvariant demo` runs the whole pipeline on
[examples/demo-checkout](examples/demo-checkout/): a checkout service whose
seven conventional unit tests pass, but whose idempotency key changes between
client retries.

```
1. Score the buggy service on held-apart evaluation scenarios
  public unit tests            7 passed, 0 failed
  failing scenarios            12/60
  duplicate charges            13
2. Repair loop with a scripted patch agent (applies fix.patch)
  violated invariant           no_duplicate_charge
  counterexample               1 step(s) after 10 re-runs
  accepted                     True
3. Score the repaired service on the same evaluation scenarios
  failing scenarios            0/60
4. Control: the null agent (no change) must be rejected
  accepted                     False
```

The minimal counterexample is one checkout, one provider timeout *after* the
card was charged, and the first charge's webhook never arriving before the
client's retry. The repair step here applies a known patch; it demonstrates
the pipeline and its gates, not any model's repair ability.

## Repository layout

| Path | Contents |
|---|---|
| `fininvariant/` | framework (Apache-2.0) |
| `benchmark/invariants/` | invariant library (CC BY 4.0) |
| `benchmark/tasks/` | dev-split tasks (CC BY 4.0 data, Apache-2.0 code) |
| `benchmark/test_metadata/` | hash commitments for held-out tasks |
| `examples/` | the demonstration task |
| `experiments/` | configs, scripts, raw and processed results |
| `paper/` | IEEE-format manuscript |
| `docs/` | protocol, literature review, architecture, ADRs, cards |

## Research documents

* [Reviewer brief](docs/reviewer_brief.md): one page for an independent reviewer
* [Research protocol (pre-registered)](docs/research_protocol.md)
* [Literature review](docs/literature_review.md) and
  [related-work matrix](docs/related_work_matrix.csv)
* [Benchmark card](docs/benchmark_card.md), [dataset card](docs/dataset_card.md),
  [reproducibility](docs/reproducibility_checklist.md) and
  [release](docs/release_checklist.md) checklists, [run cards](experiments/run_cards/)
* [Metrics](docs/metrics.md), [service contract](docs/service_contract.md),
  [held-out policy](docs/heldout_policy.md), [use of generative AI](docs/ai_use.md)

## Safety

Everything runs locally. No real payment provider, account, card or customer
record is used. Tasks run untrusted code in subprocesses; use the container or
a disposable VM for agent runs. See [SECURITY.md](SECURITY.md).

## License

Framework code: Apache-2.0 ([LICENSE](LICENSE)). Original benchmark data and
documentation: CC BY 4.0 ([LICENSE-DATA](LICENSE-DATA)).

## Citation

See [CITATION.cff](CITATION.cff). No archival release or DOI exists yet.
