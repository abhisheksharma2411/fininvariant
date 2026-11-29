"""Benchmark task model: manifest loading, validation, seeds, public tests."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from fininvariant.spec.loader import Invariant, load_dir
from fininvariant.verification.evaluate import SystemSpec

ROOT = Path(__file__).resolve().parent.parent
TASK_SCHEMA = Path(__file__).parent / "spec" / "schemas" / "task-v1.schema.json"
INVARIANTS = ROOT / "benchmark" / "invariants"
PRIVATE = ROOT / "private"


@dataclass
class TestResult:
    ok: bool
    passed: int
    failed: int
    output: str = field(repr=False, default="")


@dataclass
class Task:
    id: str
    dir: Path
    manifest: dict[str, Any]

    @classmethod
    def load(cls, task_dir: Path) -> Task:
        m = yaml.safe_load((task_dir / "task.yaml").read_text())
        jsonschema.validate(m, json.loads(TASK_SCHEMA.read_text()))
        if m["id"] != task_dir.name:
            raise ValueError(f"task id {m['id']!r} does not match directory {task_dir.name!r}")
        return cls(m["id"], task_dir, m)

    @property
    def repo(self) -> Path:
        return self.dir / "repo"

    @property
    def language(self) -> str:
        return str(self.manifest["language"])

    @property
    def edit_scope(self) -> list[str]:
        return list(self.manifest["edit_scope"])

    @property
    def requirement(self) -> str:
        return (self.dir / "requirement.md").read_text()

    def invariants(self) -> list[Invariant]:
        allinv = load_dir(INVARIANTS)
        caps = set(self.manifest["capabilities"])
        sel = self.manifest.get("invariants", "applicable")
        if sel == "applicable":
            return [i for i in allinv.values() if i.applies_to(caps)]
        missing = [x for x in sel if x not in allinv]
        if missing:
            raise ValueError(f"{self.id}: unknown invariants {missing}")
        return [allinv[x] for x in sel]

    def system(self, repo: Path | None = None) -> SystemSpec:
        g = self.manifest["generator"]
        return SystemSpec(
            self.language,
            (repo or self.repo).resolve(),
            self.manifest["runtime_config"],
            self.invariants(),
            g["family"],
            g.get("params", {}),
        )

    # -- seeds ---------------------------------------------------------------

    def discovery_seeds(self, n: int = 40) -> list[int]:
        """Public seeds the repair loop may use (0..n-1)."""
        return list(range(n))

    def fresh_seeds(self, n: int = 40) -> list[int]:
        """Seeds the repair gates use to check generalisation (public)."""
        return list(range(10_000, 10_000 + n))

    def evaluation_seeds(self, n: int | None = None) -> list[int]:
        """Seeds for final scoring. Dev split: public salt. Test split: a salt kept
        in private/salts.json, outside version control (docs/heldout_policy.md)."""
        n = n or int(self.manifest["evaluation"]["n_scenarios"])
        if self.manifest["split"] == "dev":
            salt = "fininvariant-dev-eval-v1"
        else:
            salts = json.loads((PRIVATE / "salts.json").read_text())
            salt = salts[self.manifest["evaluation"]["salt_id"]]
        return [
            int.from_bytes(hashlib.sha256(f"{salt}:{self.id}:{i}".encode()).digest()[:4], "big")
            for i in range(n)
        ]

    # -- public tests ------------------------------------------------------------

    def run_public_tests(self, repo: Path | None = None, timeout_s: int = 300) -> TestResult:
        return run_tests(
            self.language, (repo or self.repo), self.manifest["public_tests"]["command"], timeout_s
        )


def run_tests(language: str, repo: Path, command: list[str], timeout_s: int = 300) -> TestResult:
    cmd = [sys.executable if c == "{python}" else c for c in command]
    # Strip coverage hooks inherited from a parent pytest-cov run: the task's
    # own test process must not write coverage data into the framework's.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COV_CORE", "COVERAGE"))}
    env.update({"PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"})
    try:
        r = subprocess.run(
            cmd, cwd=repo, capture_output=True, text=True, timeout=timeout_s, env=env
        )
    except subprocess.TimeoutExpired:
        return TestResult(False, 0, 0, "timeout")
    out = r.stdout + r.stderr
    passed = failed = 0
    if language == "python":
        m = re.search(r"(\d+) passed", out)
        f = re.search(r"(\d+) (failed|error)", out)
        passed, failed = int(m.group(1)) if m else 0, int(f.group(1)) if f else 0
    else:
        m = re.search(r"# pass (\d+)", out)
        f = re.search(r"# fail (\d+)", out)
        passed, failed = int(m.group(1)) if m else 0, int(f.group(1)) if f else 0
    shutil.rmtree(repo / ".pytest_cache", ignore_errors=True)
    return TestResult(r.returncode == 0 and failed == 0, passed, failed, out[-4000:])


def all_tasks(root: Path | None = None) -> list[Task]:
    base = root or ROOT / "benchmark" / "tasks"
    return [Task.load(p) for p in sorted(base.iterdir()) if (p / "task.yaml").exists()]
