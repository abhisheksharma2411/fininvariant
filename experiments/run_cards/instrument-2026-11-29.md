# Run card: instrument experiment, 2026-11-29

| Field | Value |
|---|---|
| Experiment | RQ1 detection (O1-O4), RQ4 provider transfer, RQ5 starter impact |
| Language model | none |
| Paid services | none |
| Command | `python experiments/scripts/run_instrument.py` |
| Code commit | 49040e4 (clean tree, `dirty_inputs: []`, private-input digest 8a03e923...) |
| Results commit | c09d8a6 (run 3; run 2 at a38f57f) |
| Environment | Python 3.12.13, Node v25.2.1, macOS 27.2.1 arm64 |
| Finished (UTC) | 2026-11-29T12:34:27Z; wall time about 10 minutes |
| Tasks | 30 (23 dev, 7 held-out test), all valid per `task_validation.json` (commit a23eaed) |
| Scenarios | 60 evaluation histories per task; dev seeds from the public salt, test seeds from the private salt (hash committed) |
| Trials | 1 (the instrument is deterministic) |

## Outputs

* `experiments/raw/instrument.json`: per-task rows for dev; test as an aggregate.
* `experiments/processed/instrument_summary.json`: aggregates, Wilson
  intervals, McNemar tests, RQ4 matched classes.
* `private/instrument_test_split.json`: per-task test rows (not tracked).
* Paper tables: `experiments/scripts/make_tables.py`, checked by
  `scripts/verify_claims.py`.

## Deviations and repeats

* Run 1 (from eaaee17) was repeated because its provenance block was wrong
  (a parsing bug cut one character off a path; see
  `experiments/raw/superseded/README.md`). Run 2 is identical in every
  measurement. Both are kept.
* The protocol amendment log (`docs/research_protocol.md`) records three
  entries made on this date, all after run 1 was read: the RQ1 population,
  that O3 detection is guaranteed by validity condition V1, and that the
  ledger invariants were written alongside the held-out ledger family.

* Run 3 (from 49040e4) followed an adversarial review. It adds
  once-per-scenario impact attribution (`impact_minor_units_once`), the
  public suite size per task and per-provider RQ4 intervals, and records a
  digest of the private inputs. Every measurement present in run 2 is
  identical in run 3.

## Checks done

* Positive control for O2 (`tests/test_oracle_control.py`): a planted
  exception is reported by the Python and the TypeScript driver.
* Determinism: run 1 and run 2 produce identical results.
