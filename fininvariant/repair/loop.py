"""Counterexample-guided repair loop with acceptance gates.

A candidate patch is accepted only if all six gates pass:

  G1 trigger     the minimised counterexample no longer violates its invariant
  G2 tests       the public tests pass
  G3 fresh       every applicable invariant holds on fresh generated scenarios
  G4 invariants  no invariant evaluation errors on those scenarios
  G5 regression  no invariant that held on the starter now fails
  G6 integrity   the static anti-cheating checks find nothing

The loop sees only discovery and fresh seeds. Final scoring uses evaluation
seeds the loop never touches (fininvariant.scoring.score).
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from fininvariant.repair.agents import Agent
from fininvariant.repair.anticheat import check_patch
from fininvariant.repair.package import build
from fininvariant.tasks import Task
from fininvariant.verification.counterexample import minimise
from fininvariant.verification.evaluate import evaluate, run_and_check

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


@dataclass
class GateReport:
    trigger: bool
    tests: bool
    fresh: bool
    invariants: bool
    regression: bool
    integrity: bool
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def accepted(self) -> bool:
        return all(
            [self.trigger, self.tests, self.fresh, self.invariants, self.regression, self.integrity]
        )


def copy_repo(src: Path, dst: Path) -> Path:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        src, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules")
    )
    return dst


def run_gates(
    task: Task,
    work: Path,
    cx: dict[str, Any] | None,
    n_fresh: int = 30,
    starter_failed: set[str] | None = None,
) -> GateReport:
    spec = task.system(work)
    details: dict[str, Any] = {}
    trigger = True
    if cx is not None:
        o = run_and_check(spec, cx["scenario"])
        trigger = (
            cx["invariant"]["id"] not in o.check.failed_ids() and o.run.protocol_failure is None
        )
    tr = task.run_public_tests(work)
    details["tests"] = {"passed": tr.passed, "failed": tr.failed}
    rep = evaluate(spec, task.fresh_seeds(n_fresh))
    failed_now = {i for o in rep.outcomes for i in o.check.failed_ids()}
    errors = {i for o in rep.outcomes for i in o.check.errors}
    details["fresh_failed_invariants"] = sorted(failed_now)
    details["protocol_failures"] = sum(1 for o in rep.outcomes if o.run.protocol_failure)
    regressed = sorted(failed_now - (starter_failed or set())) if starter_failed is not None else []
    details["regressed_invariants"] = regressed
    ac = check_patch(task.repo, work, task.edit_scope, cx)
    details["anticheat"] = [f.to_json() for f in ac.findings]
    details["changed_files"] = ac.changed_files
    return GateReport(trigger, tr.ok, rep.passed, not errors, not regressed, ac.clean, details)


def _pick_target(failed: set[str], task: Task) -> str:
    sev = {i.id: SEVERITY_ORDER[i.severity] for i in task.invariants()}
    return sorted(failed, key=lambda i: (sev.get(i, 9), i))[0]


def repair(
    task: Task,
    agent: Agent,
    condition: str,
    workroot: Path,
    max_iters: int = 3,
    n_discovery: int = 40,
    n_fresh: int = 30,
    provider_notes: str = "",
) -> dict[str, Any]:
    """Run the loop and return a JSON-serialisable trajectory."""
    t0 = time.perf_counter()
    work = copy_repo(task.repo, workroot / "work")
    starter_rep = evaluate(task.system(task.repo), task.fresh_seeds(n_fresh))
    starter_failed = {i for o in starter_rep.outcomes for i in o.check.failed_ids()}
    traj: dict[str, Any] = {
        "task": task.id,
        "agent": agent.name,
        "condition": condition,
        "max_iters": max_iters,
        "iterations": [],
        "accepted": False,
        "starter_fresh_failed": sorted(starter_failed),
    }
    for it in range(1, max_iters + 1):
        rep = evaluate(task.system(work), task.discovery_seeds(n_discovery))
        step: dict[str, Any] = {"iteration": it}
        if rep.passed:
            step["discovery"] = "no violation found"
            gates = run_gates(task, work, None, n_fresh, starter_failed)
            step["gates"] = asdict(gates) | {"accepted": gates.accepted}
            traj["iterations"].append(step)
            traj["accepted"] = gates.accepted
            break
        failing = rep.failing()[0]
        target = (
            _pick_target(failing.check.failed_ids() or {"protocol"}, task)
            if failing.check.failed_ids()
            else None
        )
        if target is None:
            step["discovery"] = f"protocol failure: {failing.run.protocol_failure}"
            traj["iterations"].append(step)
            break
        cx = minimise(task.system(work), failing, target)
        pkg = build(
            condition, task.id, task.requirement, task.edit_scope, work, failing, cx, provider_notes
        )
        prompt = pkg.render(cx.to_markdown())
        (workroot / f"prompt_{it}.md").write_text(prompt)
        res = agent.propose(pkg, prompt, work)
        gates = run_gates(task, work, cx.to_json(), n_fresh, starter_failed)
        step.update(
            {
                "target_invariant": target,
                "scenario": failing.scenario["id"],
                "shrink_runs": cx.shrink_runs,
                "minimal_steps": len(cx.scenario["steps"]),
                "prompt_chars": len(prompt),
                "agent_ok": res.ok,
                "agent_note": res.note[-500:],
                "agent_usage": res.usage,
                "gates": asdict(gates) | {"accepted": gates.accepted},
            }
        )
        traj["iterations"].append(step)
        if gates.accepted:
            traj["accepted"] = True
            break
    traj["wall_s"] = round(time.perf_counter() - t0, 1)
    (workroot / "trajectory.json").write_text(json.dumps(traj, indent=1, default=str))
    return traj
