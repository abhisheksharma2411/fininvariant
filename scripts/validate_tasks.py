"""Validate every benchmark task. A task is valid only if:

  V1  the starter violates at least one of its expected invariants on the
      evaluation scenarios;
  V2  the reference solution (starter + private reference patch) passes every
      applicable invariant on discovery, fresh and evaluation scenarios, with
      no protocol failure;
  V3  the public tests pass on the reference solution.

Also recorded (not a validity condition): whether the public tests already
fail on the starter, i.e. whether conventional tests catch the defect.

Writes experiments/processed/task_validation.json (dev tasks in full, test
tasks aggregated) and private/validation_test_split.json (test tasks in full).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from experiments.scripts.provenance import provenance  # noqa: E402
from fininvariant.tasks import PRIVATE, Task, all_tasks  # noqa: E402
from fininvariant.verification.evaluate import evaluate  # noqa: E402


def apply_reference(task: Task, dest: Path) -> Path:
    shutil.copytree(task.repo, dest, ignore=shutil.ignore_patterns("__pycache__"))
    patch = (PRIVATE / "reference" / f"{task.id}.patch").read_text()
    subprocess.run(["patch", "-p1", "-s", "--batch"], input=patch, text=True, cwd=dest, check=True)
    return dest


def validate(task: Task) -> dict[str, Any]:
    expected = set(task.manifest["fault"].get("expected_invariants", []))
    ev_seeds = task.evaluation_seeds()
    starter = evaluate(task.system(), ev_seeds)
    s_failed = {i for o in starter.outcomes for i in o.check.failed_ids()}
    s_rate = {i: v["failed"] for i, v in starter.per_invariant().items() if v["failed"]}
    st_tests = task.run_public_tests()
    with tempfile.TemporaryDirectory() as tmp:
        ref = apply_reference(task, Path(tmp) / "ref")
        seeds = task.discovery_seeds() + task.fresh_seeds() + ev_seeds
        rrep = evaluate(task.system(ref), seeds)
        r_failed = sorted({i for o in rrep.outcomes for i in o.check.failed_ids()})
        r_proto = sum(1 for o in rrep.outcomes if o.run.protocol_failure)
        r_tests = task.run_public_tests(ref)
    v1 = bool(s_failed & expected)
    v2 = not r_failed and r_proto == 0
    v3 = r_tests.ok
    return {
        "task": task.id,
        "split": task.manifest["split"],
        "language": task.language,
        "provider": task.manifest["provider"],
        "categories": task.manifest["categories"],
        "fault_class": task.manifest["fault"]["class"],
        "valid": v1 and v2 and v3,
        "V1_starter_violates_expected": v1,
        "V2_reference_passes_all": v2,
        "V3_reference_public_tests": v3,
        "starter_failing_scenarios": len(starter.failing()),
        "evaluation_scenarios": len(ev_seeds),
        "starter_failed_invariants": s_rate,
        "unexpected_starter_failures": sorted(s_failed - expected),
        "starter_public_tests_fail": not st_tests.ok,
        "starter_public_tests": {"passed": st_tests.passed, "failed": st_tests.failed},
        "reference_failed_invariants": r_failed,
        "reference_protocol_failures": r_proto,
        "reference_scenarios": len(seeds),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    tasks = all_tasks()
    held = PRIVATE / "heldout"
    if held.exists():
        tasks += all_tasks(held)
    if args.only:
        tasks = [t for t in tasks if t.id in args.only]
    results = []
    for t in tasks:
        r = validate(t)
        results.append(r)
        flag = "ok " if r["valid"] else "BAD"
        print(
            f"{flag} {t.id:<12} starter {r['starter_failing_scenarios']:>3}/{r['evaluation_scenarios']} "
            f"fail {sorted(r['starter_failed_invariants'])} tests_catch={r['starter_public_tests_fail']}"
            + ("" if r["valid"] else f"  ref_failed={r['reference_failed_invariants']}")
        )
    dev = [r for r in results if r["split"] == "dev"]
    test = [r for r in results if r["split"] == "test"]
    out = {
        "provenance": provenance(),
        "dev": dev,
        "test_aggregate": {
            "tasks": len(test),
            "valid": sum(r["valid"] for r in test),
            "public_tests_catch": sum(r["starter_public_tests_fail"] for r in test),
        },
    }
    if not args.only:
        (ROOT / "experiments" / "processed").mkdir(parents=True, exist_ok=True)
        (ROOT / "experiments" / "processed" / "task_validation.json").write_text(
            json.dumps(out, indent=1) + "\n"
        )
        (PRIVATE / "validation_test_split.json").write_text(json.dumps(test, indent=1) + "\n")
    bad = [r["task"] for r in results if not r["valid"]]
    print(f"{len(results) - len(bad)}/{len(results)} valid" + (f"; invalid: {bad}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
