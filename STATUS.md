# STATUS

Last updated: 2026-11-29. Read this first when resuming.

## Current milestone

**M0, M1, M2 done; M3 (instrument experiments) done; M4 (model experiments)
not started and blocked on a cost approval.** Roadmap: GitHub issues #1-#7
(label `roadmap`).

## Completed

* **M0 research foundation**: literature review (76 verified references),
  related-work matrix, citation verification log, pre-registered protocol,
  provider semantics traced to official docs, architecture and ADRs
  0001-0006, metrics, service contract, held-out policy, AI-use disclosure,
  licenses and metadata, CI, container, pinned lockfile.
* **M1 executable framework**: invariant DSL v1 (35 invariants), reference
  models, Stripe-like / Paddle-like / PayPal-like emulators, discrete-event
  harness with Python and TypeScript drivers, checkout and invoicing
  generators, metamorphic transforms, ddmin shrinker, checker, repair loop
  with six gates and anti-cheating checks, scoring, demo.
* **M2 pilot benchmark**: 30 tasks, all valid (V1-V3):
  * dev (public, `benchmark/tasks/`): 15 Python payments tasks across the
    three emulators, 8 TypeScript invoicing tasks;
  * test (held out, `private/heldout/`): 7 TypeScript ledger tasks;
    sha256 commitments for the bundles and the test salt in
    `benchmark/test_metadata/commitments.json`.
  * Results: `experiments/processed/task_validation.json` (commit a23eaed).
* **M3 instrument experiments** (no model, no paid service): results commit
  a38f57f, run card `experiments/run_cards/instrument-2026-11-29.md`.
  * RQ1: public tests catch 5/30 defects, the exception-only oracle 0/30,
    invariants 30/30. **The 30/30 is guaranteed by construction** (V1), so
    the finding is what the baselines miss. A positive control shows O2 can
    fire.
  * RQ4: 3/3 matched defect classes detected under all three emulators with
    0 invariant edits.
  * RQ5: starter impacts per category and currency, each scenario's error
    counted once per category (paper Table III).
  * An adversarial review (2026-11-29) reproduced every number and found
    overclaims; fixes and disclosures are in the protocol amendment log and
    the paper (results commit c09d8a6, run 3).
* **Paper**: instrument sections filled from generated tables; every prose
  number checked by `scripts/verify_claims.py` (in CI). Builds to 4 pages,
  no warnings. Model-result tables stay `TBD`.

## Reproduce

```bash
make setup     # .venv with requirements-dev.lock (needs uv)
make check     # ruff, mypy, pytest with coverage (66 tests)
make smoke     # validate specs and tasks, run the demo
make paper     # regenerate tables, verify claims, build PDF
docker build -t fininvariant . && docker run --rm fininvariant
```

Task validation and the instrument need `private/` (reference solutions are
private for every split). See `docs/reproducibility_checklist.md`.

## Test status

66 tests pass locally (Python 3.12.13, Node 25.2.1); ruff and mypy clean;
CI green on Python 3.11/3.12/3.13 with Node 22, plus gitleaks and pip-audit.

## Known problems

* Subscriptions family not built (issue #1); its 9 invariants are
  unit-tested but not exercised by a task.
* Fault-localisation metadata and metric not built (issue #5).
* Mutation score defined but not computed (issue #4).
* Some tasks are exposed rarely (minimum 1 of 60 evaluation histories);
  generator distributions are per family by design and were not tuned.
* Local `uvx pip-audit` fails on this machine (Python 3.14 ensurepip
  crash); CI runs pip-audit successfully.

## Research limitations (carried into the paper)

* Single author; defects are authored mutations; Claude-assisted
  construction (contamination threat for Claude-family models).
* Public tests were written with the defect known (O1 is not independent;
  issue #3 adds an agent-written test baseline).
* O3 detection is complete by construction (V1).
* The ledger invariants were written while building the held-out ledger
  family; the test split is held out from repair-loop development only.
* Emulators simplify providers (docs/provider_semantics.md).

## Decisions pending from the project owner

1. Approve (or not) the cost of model-based experiments (issue #2); no paid
   API has been called.
2. Held-out release strategy (issue #6).
3. Archival release / Zenodo DOI (issue #7): waits for the explicit
   instruction `APPROVE ZENODO RELEASE`.
4. Target venue (template and anonymisation rules before the final PDF).

## Next actions

1. Decide whether to retitle the paper (the review notes the title names repair, which has not been evaluated).
2. Prepare the paid-run cost estimate for issue #2 and ask for approval.
3. Subscriptions family (issue #1).
