# Prices $/MTok from the claude-api skill model table (cached 2026-11-03).
# cache write assumed 1.25x input (5-minute TTL), cache read as listed.
P = {"opus-5.5": (4.0, 20.0, 0.20), "sonnet-5.5": (2.0, 10.0, 0.10)}
# Per repair episode (up to 3 loop iterations, agent with tools):
#   input_total = all input tokens summed over turns (context is re-sent each turn)
#   cached_frac = share of input_total served from cache
#   output      = visible output + thinking
SCEN = {
    "low": (250_000, 0.85, 8_000),
    "mid": (750_000, 0.85, 16_000),
    "high": (2_000_000, 0.80, 40_000),
}
EPISODES = {
    "RQ2/RQ3/RQ5 grid: 6 arms x 30 tasks x 5 trials": 6 * 30 * 5,
    "RQ7 ablations: 6 x 23 dev tasks x 5 trials": 6 * 23 * 5,
}
TESTGEN = 30 * 5  # issue #3: agent writes unit tests from requirement.md, ~40k in / 8k out each


def ep_cost(model, s):
    i, o, cr = P[model]
    tin, frac, out = SCEN[s]
    cached = tin * frac
    fresh = tin - cached
    return (fresh * i * 1.25 + cached * cr + out * o) / 1e6


for model in P:
    print(f"== {model}")
    for s in SCEN:
        per = ep_cost(model, s)
        lines = {k: n * per for k, n in EPISODES.items()}
        i, o, _ = P[model]
        tg = TESTGEN * (40_000 * i + 8_000 * o) / 1e6
        tot = sum(lines.values()) + tg
        print(
            f"  {s:4} per-episode ${per:5.2f}  "
            + "  ".join(f"{v:8.0f}" for v in lines.values())
            + f"  testgen {tg:5.0f}  TOTAL ${tot:,.0f}"
        )
pilot = 3 * 3 * 1  # 3 tasks x 3 conditions x 1 trial, to measure real token use
lo, hi = pilot * ep_cost("opus-5.5", "low"), pilot * ep_cost("opus-5.5", "high")
print(f"calibration pilot (9 episodes, opus-5.5): ${lo:.0f}-${hi:.0f}")
