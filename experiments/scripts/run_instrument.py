"""Instrument experiments (no language model): RQ1 detection, RQ4 transfer,
RQ5 starter monetary impact. Protocol: docs/research_protocol.md.

Oracles, all on the same evaluation scenarios of each task:
  O1  public unit tests fail on the starter;
  O2  exception-only oracle: the starter raises an exception or breaks the
      protocol in a scenario where the reference solution does not
      (property-based testing without financial invariants);
  O3  some non-metamorphic invariant is violated;
  O4  O3 or a metamorphic invariant is violated.

Writes experiments/raw/instrument.json (dev tasks per task; test tasks only as
aggregates), private/instrument_test_split.json (test tasks per task) and
experiments/processed/instrument_summary.json.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.scripts.provenance import provenance  # noqa: E402
from fininvariant.scoring.stats import mcnemar_exact, wilson  # noqa: E402
from fininvariant.tasks import PRIVATE, Task, all_tasks  # noqa: E402
from fininvariant.verification.evaluate import evaluate  # noqa: E402


def reference_copy(task: Task, dest: Path) -> Path:
    shutil.copytree(task.repo, dest, ignore=shutil.ignore_patterns("__pycache__"))
    patch = (PRIVATE / "reference" / f"{task.id}.patch").read_text()
    subprocess.run(["patch", "-p1", "-s", "--batch"], input=patch, text=True, cwd=dest, check=True)
    return dest


def measure(task: Task) -> dict[str, Any]:
    seeds = task.evaluation_seeds()
    meta = {i.id for i in task.invariants() if i.kind == "metamorphic"}
    starter = evaluate(task.system(), seeds)
    with tempfile.TemporaryDirectory() as tmp:
        ref = evaluate(task.system(reference_copy(task, Path(tmp) / "ref")), seeds)
    first: dict[str, int | None] = {"O2": None, "O3": None, "O4": None}
    per_scn = []
    for k, (o, r) in enumerate(zip(starter.outcomes, ref.outcomes, strict=True)):
        exc_s = bool(o.run.service_errors or o.run.protocol_failure)
        exc_r = bool(r.run.service_errors or r.run.protocol_failure)
        failed = o.check.failed_ids()
        o2 = exc_s and not exc_r
        o3 = bool(failed - meta)
        o4 = bool(failed)
        for name, hit in (("O2", o2), ("O3", o3), ("O4", o4)):
            if hit and first[name] is None:
                first[name] = k
        per_scn.append({"O2": o2, "O3": o3, "O4": o4})
    tests = task.run_public_tests()
    s = starter.summary()
    return {
        "task": task.id,
        "split": task.manifest["split"],
        "language": task.language,
        "provider": task.manifest["provider"],
        "family": task.manifest["family"],
        "fault_class": task.manifest["fault"]["class"],
        "categories": task.manifest["categories"],
        "scenarios": len(seeds),
        "detected": {
            "O1": not tests.ok,
            "O2": any(x["O2"] for x in per_scn),
            "O3": any(x["O3"] for x in per_scn),
            "O4": any(x["O4"] for x in per_scn),
        },
        "detecting_scenarios": {k: sum(x[k] for x in per_scn) for k in ("O2", "O3", "O4")},
        "first_detection_index": first,
        "reference_exception_scenarios": sum(
            1 for r in ref.outcomes if r.run.service_errors or r.run.protocol_failure
        ),
        "starter_failed_invariants": {
            k: v["failed"] for k, v in s["per_invariant"].items() if v["failed"]
        },
        "impact_minor_units": s["impact_minor_units"],
        "impact_minor_units_once": s["impact_minor_units_once"],
        "public_tests_total": tests.passed + tests.failed,
        "duplicate_charges": s["duplicate_charges"],
        "divergence_seconds": s["divergence_seconds"],
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    det = {k: sum(r["detected"][k] for r in rows) for k in ("O1", "O2", "O3", "O4")}
    out: dict[str, Any] = {
        "tasks": n,
        "detected": det,
        "detected_wilson95": {k: wilson(v, n) for k, v in det.items()},
    }
    for a, b in (("O3", "O1"), ("O3", "O2")):
        only_a = sum(r["detected"][a] and not r["detected"][b] for r in rows)
        only_b = sum(r["detected"][b] and not r["detected"][a] for r in rows)
        out[f"mcnemar_{a}_vs_{b}"] = {
            "only_" + a: only_a,
            "only_" + b: only_b,
            "p_exact": mcnemar_exact(only_a, only_b),
        }
    return out


def main() -> int:
    tasks = all_tasks()
    if (PRIVATE / "heldout").exists():
        tasks += all_tasks(PRIVATE / "heldout")
    rows = []
    for t in tasks:
        r = measure(t)
        rows.append(r)
        print(t.id, r["detected"], r["detecting_scenarios"], flush=True)
    dev = [r for r in rows if r["split"] == "dev"]
    test = [r for r in rows if r["split"] == "test"]
    # RQ4: matched defect classes across providers (dev payments family).
    matched: dict[str, dict[str, Any]] = defaultdict(dict)
    for r in dev:
        if r["family"] == "payments_py":
            matched[r["fault_class"]][r["provider"]] = {
                "O3": r["detected"]["O3"],
                "detecting_scenarios": r["detecting_scenarios"]["O3"],
            }
    rq4 = {k: v for k, v in matched.items() if len(v) == 3}
    # Per-provider detection over every dev payments task (protocol: Wilson CIs).
    pay = [r for r in dev if r["family"] == "payments_py"]
    rq4_by_provider = {}
    for prov in sorted({r["provider"] for r in pay}):
        rs = [r for r in pay if r["provider"] == prov]
        k = sum(r["detected"]["O3"] for r in rs)
        rq4_by_provider[prov] = {"tasks": len(rs), "detected_O3": k, "wilson95": wilson(k, len(rs))}
    summary = {
        "provenance": provenance(),
        "all": aggregate(rows),
        "dev": aggregate(dev),
        "test": aggregate(test) if test else None,
        "by_language": {
            lang: aggregate([r for r in rows if r["language"] == lang])
            for lang in sorted({r["language"] for r in rows})
        },
        "rq4_matched_classes": rq4,
        "rq4_by_provider": rq4_by_provider,
    }
    raw = {
        "provenance": summary["provenance"],
        "dev_tasks": dev,
        "test_tasks_aggregate": summary["test"],
    }
    (ROOT / "experiments" / "raw").mkdir(parents=True, exist_ok=True)
    (ROOT / "experiments" / "raw" / "instrument.json").write_text(json.dumps(raw, indent=1) + "\n")
    (PRIVATE / "instrument_test_split.json").write_text(json.dumps(test, indent=1) + "\n")
    (ROOT / "experiments" / "processed" / "instrument_summary.json").write_text(
        json.dumps(summary, indent=1) + "\n"
    )
    print(json.dumps(summary["all"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
