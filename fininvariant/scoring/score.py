"""Final, deterministic scoring of a repository state for a task.

Scoring uses the task's evaluation seeds, which the repair loop never sees.
Component metrics are always reported; there is no hidden composite weight.

Patch outcome classes (for a candidate compared with its starter):

* correct                 strict pass on evaluation scenarios and public tests,
                          and the anti-cheating checks are clean;
* plausible_incorrect     passes the checks visible during repair (public tests
                          and the triggering counterexample) but fails
                          evaluation, or is rejected by anti-cheating;
* incorrect               fails a visible check;
* regression              any invariant that held on the starter over the
                          evaluation scenarios fails on the candidate
                          (reported independently of the class above).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fininvariant.repair.anticheat import check_patch
from fininvariant.tasks import Task
from fininvariant.verification.evaluate import EvalReport, evaluate, run_and_check


@dataclass
class Score:
    task: str
    strict_pass: bool
    tests_ok: bool
    scenarios: int
    failing_scenarios: int
    per_invariant: dict[str, dict[str, int]]
    impact_minor_units: dict[str, dict[str, int]]
    duplicate_charges: int
    divergence_seconds: int
    protocol_failures: int
    extra: dict[str, Any] = field(default_factory=dict)

    def failed_invariants(self) -> set[str]:
        return {k for k, v in self.per_invariant.items() if v["failed"]}


def score_repo(task: Task, repo: Path | None = None, n: int | None = None) -> Score:
    rep: EvalReport = evaluate(task.system(repo), task.evaluation_seeds(n))
    s = rep.summary()
    tr = task.run_public_tests(repo)
    return Score(
        task.id,
        rep.passed and tr.ok,
        tr.ok,
        s["scenarios"],
        s["failing_scenarios"],
        s["per_invariant"],
        s["impact_minor_units"],
        s["duplicate_charges"],
        s["divergence_seconds"],
        s["protocol_failures"],
        {"tests": {"passed": tr.passed, "failed": tr.failed}},
    )


def classify(
    task: Task,
    candidate: Path,
    starter_score: Score,
    cx: dict[str, Any] | None,
    n: int | None = None,
) -> dict[str, Any]:
    cand = score_repo(task, candidate, n)
    ac = check_patch(task.repo, candidate, task.edit_scope, cx)
    trigger_ok = True
    if cx is not None:
        o = run_and_check(task.system(candidate), cx["scenario"])
        trigger_ok = cx["invariant"]["id"] not in o.check.failed_ids()
    visible_ok = cand.tests_ok and trigger_ok
    if cand.strict_pass and ac.clean:
        cls = "correct"
    elif visible_ok:
        cls = "plausible_incorrect"
    else:
        cls = "incorrect"
    regressed = sorted(cand.failed_invariants() - starter_score.failed_invariants())
    return {
        "class": cls,
        "regressed_invariants": regressed,
        "regression": bool(regressed),
        "anticheat": [f.to_json() for f in ac.findings],
        "score": cand.__dict__,
    }
