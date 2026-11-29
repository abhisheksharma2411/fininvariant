# Cost estimate for the model-based experiments (issue #2)

**Status: estimate only. No paid API has been called. Nothing runs until the
project owner approves a budget.**

Prices (USD per million tokens, Anthropic first-party API, model table
cached 2026-11-03): Claude Opus 5.5 input 4, output 20, cache read 0.20;
Claude Sonnet 5.5 input 2, output 10, cache read 0.10. Cache writes are
assumed at 1.25x input. Re-check prices before approving.

## What is counted

| Block | Episodes per model |
|---|---|
| RQ2/RQ3/RQ5 grid: 6 arms x 30 tasks x 5 trials | 900 |
| RQ7 ablations: 6 ablations x 23 dev tasks x 5 trials | 690 |
| Issue #3 test-writing baseline: 30 tasks x 5 trials | 150 (single calls) |

A repair episode is up to 3 loop iterations of a tool-using agent. Each
task's repository plus requirement is about 7k tokens (measured: median
24k characters). Because the agent re-sends its context on every turn, the
summed input per episode is far larger than the repository.

| Scenario | Summed input / episode | Cached share | Output / episode |
|---|---|---|---|
| low | 250k | 85% | 8k |
| mid | 750k | 85% | 16k |
| high | 2M | 80% | 40k |

## Estimate (per model, all blocks)

| Model | low | mid | high |
|---|---|---|---|
| Claude Opus 5.5 | $668 | $1,654 | $5,009 |
| Claude Sonnet 5.5 | $334 | $827 | $2,504 |

Two models (the protocol compares within one model, and across models
within one arm) cost the sum of their rows.

## Recommended first step

A calibration pilot of 9 episodes on Claude Opus 5.5 (3 dev tasks x 3
information conditions x 1 trial), estimated at $4-$28, to measure real
token use and replace the scenarios above with measured numbers before the
full budget is approved. Pilot episodes are not part of the results.

Reproduce: `python experiments/scripts/cost_estimate.py`.
