"""End-to-end demonstration on examples/demo-checkout.

    buggy billing service -> generated event trace -> violated invariant
    -> minimised counterexample -> repair proposal -> verified patch
    -> before/after score

The "repair proposal" step uses a scripted agent that applies the patch in
examples/demo-checkout/fix.patch. No language model is called. The demo shows
the pipeline and its gates; it is not evidence about any model's repair ability.
A second run with the null agent shows the gates rejecting an empty patch.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from fininvariant.repair.agents import NullAgent, PatchAgent
from fininvariant.repair.loop import repair
from fininvariant.scoring.score import score_repo
from fininvariant.tasks import ROOT, Task


def _line(label: str, value: object) -> None:
    print(f"  {label:<28} {value}")


def run_demo(out: Path | None = None) -> int:
    task = Task.load(ROOT / "examples" / "demo-checkout")
    out = out or Path(tempfile.mkdtemp(prefix="fininv-demo-"))
    out.mkdir(parents=True, exist_ok=True)

    print("1. Score the buggy service on held-apart evaluation scenarios")
    before = score_repo(task)
    _line(
        "public unit tests",
        f"{before.extra['tests']['passed']} passed, {before.extra['tests']['failed']} failed",
    )
    _line("failing scenarios", f"{before.failing_scenarios}/{before.scenarios}")
    _line("duplicate charges", before.duplicate_charges)
    _line("impact (minor units)", json.dumps(before.impact_minor_units))

    print("\n2. Repair loop with a scripted patch agent (applies fix.patch)")
    traj = repair(task, PatchAgent(task.dir / "fix.patch", "scripted-fix"), "full", out / "fix")
    it = traj["iterations"][0]
    _line("violated invariant", it.get("target_invariant"))
    _line(
        "counterexample", f"{it.get('minimal_steps')} step(s) after {it.get('shrink_runs')} re-runs"
    )
    _line("prompt", out / "fix" / "prompt_1.md")
    g = it["gates"]
    _line(
        "gates",
        {k: g[k] for k in ("trigger", "tests", "fresh", "invariants", "regression", "integrity")},
    )
    _line("accepted", traj["accepted"])

    print("\n3. Score the repaired service on the same evaluation scenarios")
    after = score_repo(task, out / "fix" / "work")
    _line("failing scenarios", f"{after.failing_scenarios}/{after.scenarios}")
    _line("duplicate charges", after.duplicate_charges)
    _line("impact (minor units)", json.dumps(after.impact_minor_units))
    _line("strict pass", after.strict_pass)

    print("\n4. Control: the null agent (no change) must be rejected")
    null = repair(task, NullAgent(), "full", out / "null", max_iters=1)
    _line("accepted", null["accepted"])

    ok = (
        (not before.strict_pass) and traj["accepted"] and after.strict_pass and not null["accepted"]
    )
    summary = {
        "before": before.__dict__,
        "after": after.__dict__,
        "fix_trajectory": traj,
        "null_accepted": null["accepted"],
        "demo_ok": ok,
    }
    (out / "demo_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(f"\nDemo {'OK' if ok else 'FAILED'}; artifacts in {out}")
    return 0 if ok else 1
