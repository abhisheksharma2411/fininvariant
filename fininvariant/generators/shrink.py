"""Shrink a failing scenario to a minimal one that still violates a target invariant.

Delta debugging (Zeller & Hildebrandt's ddmin) over three dimensions, repeated
to a fixpoint within a run budget:

1. client steps (faults attached to a removed step are dropped with it);
2. injected faults;
3. non-default webhook delivery plans (reset to a single prompt delivery).

Then a simplification pass rewrites delivery plans and refund fractions to
simpler values. The result is 1-minimal with respect to these operations, not
globally minimal. Every candidate is re-executed against the real service, so
a shrunk counterexample is always reproducible.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

Scenario = dict[str, Any]
Predicate = Callable[[Scenario], bool]


class Budget:
    def __init__(self, runs: int) -> None:
        self.left = runs
        self.used = 0

    def take(self) -> bool:
        if self.left <= 0:
            return False
        self.left -= 1
        self.used += 1
        return True


def _with_steps(s: Scenario, keep: list[dict[str, Any]]) -> Scenario:
    ids = {x["id"] for x in keep}
    return {**s, "steps": keep, "faults": [f for f in s.get("faults", []) if f.get("step") in ids]}


def _ddmin(
    items: list[Any], rebuild: Callable[[list[Any]], Scenario], fails: Predicate, budget: Budget
) -> list[Any]:
    n = 2
    while len(items) >= 1:
        chunk = max(1, len(items) // n)
        reduced = False
        for i in range(0, len(items), chunk):
            cand = items[:i] + items[i + chunk :]
            if not budget.take():
                return items
            if fails(rebuild(cand)):
                items, n, reduced = cand, max(n - 1, 2), True
                break
        if not reduced:
            if chunk == 1:
                break
            n = min(len(items), n * 2)
    return items


def shrink(scenario: Scenario, fails: Predicate, max_runs: int = 200) -> tuple[Scenario, int]:
    budget = Budget(max_runs)
    cur = copy.deepcopy(scenario)
    for _ in range(4):
        before = repr(cur)
        base = cur

        def by_steps(k: list[Any], c: Scenario = base) -> Scenario:
            return _with_steps(c, k)

        cur = _with_steps(cur, _ddmin(list(cur["steps"]), by_steps, fails, budget))
        base = cur

        def by_faults(k: list[Any], c: Scenario = base) -> Scenario:
            return {**c, "faults": k}

        cur = {**cur, "faults": _ddmin(list(cur.get("faults", [])), by_faults, fails, budget)}
        base = cur

        def by_plans(k: list[Any], c: Scenario = base) -> Scenario:
            return {**c, "delivery": {**c.get("delivery", {}), "by_key": dict(k)}}

        plans = list(cur.get("delivery", {}).get("by_key", {}).items())
        cur = by_plans(_ddmin(plans, by_plans, fails, budget))
        cur = _simplify(cur, fails, budget)
        if repr(cur) == before or budget.left <= 0:
            break
    cur["id"] = f"{scenario.get('id')}-min"
    return cur, budget.used


def _simplify(s: Scenario, fails: Predicate, budget: Budget) -> Scenario:
    # Shorter delays and fewer copies are easier to read.
    for key, offsets in list(s.get("delivery", {}).get("by_key", {}).items()):
        for simpler in ([1], [1, 30], [600]) if offsets else ():
            if simpler == offsets or (len(simpler) > len(offsets) and offsets != []):
                continue
            cand = copy.deepcopy(s)
            cand["delivery"]["by_key"][key] = simpler
            if budget.take() and fails(cand):
                s = cand
                break
    # Fewer client retries.
    for i, st in enumerate(s["steps"]):
        if st.get("client_retries", 0) > 1:
            cand = copy.deepcopy(s)
            cand["steps"][i]["client_retries"] = 1
            if budget.take() and fails(cand):
                s = cand
    return s
