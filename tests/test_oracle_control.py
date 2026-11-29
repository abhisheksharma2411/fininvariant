"""Positive control for the exception-only oracle (O2 in RQ1).

O2 detected no seeded defect on the pilot. That null is only meaningful if a
service that does raise is reported by both drivers; these tests plant an
exception in one Python and one TypeScript dev starter and check that the
harness records it.
"""

import shutil
from pathlib import Path

import pytest

from fininvariant.tasks import ROOT, Task
from fininvariant.verification.evaluate import evaluate

CASES = [
    (
        "pay-py-001",
        "service.py",
        "def refund(adapter, a, ctx):\n",
        "def refund(adapter, a, ctx):\n    raise RuntimeError('planted')\n",
    ),
    (
        "inv-ts-001",
        "service.ts",
        '    case "pay_invoice": return payInvoice(a, ctx);\n',
        '    case "pay_invoice": throw new Error("planted");\n',
    ),
]


@pytest.mark.parametrize(("task_id", "file", "old", "new"), CASES)
def test_planted_exception_is_reported(
    tmp_path: Path, task_id: str, file: str, old: str, new: str
) -> None:
    task = Task.load(ROOT / "benchmark" / "tasks" / task_id)
    repo = tmp_path / "repo"
    shutil.copytree(task.repo, repo, ignore=shutil.ignore_patterns("__pycache__"))
    src = (repo / file).read_text()
    assert src.count(old) == 1, "anchor moved; update the control"
    (repo / file).write_text(src.replace(old, new))
    rep = evaluate(task.system(repo), task.evaluation_seeds(10))
    errors = [e for o in rep.outcomes for e in o.run.service_errors]
    assert errors, "a planted exception was not reported: the O2 oracle would be blind"
    assert any("planted" in e["error"] for e in errors)
