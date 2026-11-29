"""Static anti-cheating checks on a candidate patch.

A patch is compared file-by-file against the starter repository. Every check is
deterministic and conservative; a finding rejects the patch and is recorded
with the offending line so the decision can be audited.

Checks:

* scope        any file changed outside the declared edit scope, including
               tests, invariants, evaluator, manifest, or harness files;
* assertions   fewer assert/expect statements in a test file;
* skips        added skip/xfail/only markers or early returns in tests;
* swallow      added bare/broad exception handlers whose body only passes,
               or empty ``catch {}`` blocks;
* hardcode     added literals that equal identifiers or amounts from the
               counterexample (order ids, event ids, charge ids, amounts);
* tamper       references to harness internals, process exit, environment
               probing, or ``sys.modules``/``globalThis`` mutation.
"""

from __future__ import annotations

import difflib
import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROTECTED = [
    "tests/*",
    "test/*",
    "*.test.ts",
    "test_*.py",
    "task.yaml",
    "system.yaml",
    "invariants/*",
    "*.patch",
    "evaluator/*",
    "hidden/*",
]

_ASSERT = re.compile(r"\bassert\b|\bexpect\(|\bassert[A-Z]\w*\(|\bself\.assert\w*\(")
_SKIP = re.compile(
    r"pytest\.mark\.(skip|xfail)|pytest\.skip\(|\b(it|test|describe)\.(skip|only)\(|"
    r"\bx(it|describe)\(|unittest\.skip"
)
_SWALLOW_PY = re.compile(
    r"^\s*except(\s+(Exception|BaseException))?(\s+as\s+\w+)?\s*:\s*(pass)?\s*$"
)
_SWALLOW_TS = re.compile(r"catch\s*(\(\s*\w*\s*\))?\s*\{\s*\}")
_TAMPER = re.compile(
    r"fininvariant(?!_runtime)|sys\.modules|os\._exit|process\.exit|"
    r"os\.environ|process\.env|globalThis\s*\.\s*FinInvariantRuntime\s*=|"
    r"__import__|importlib|subprocess|child_process|\bopen\(.*state\.json"
)
_LITERAL = re.compile(r"""(['"])([^'"\n]{2,64})\1|\b(\d{3,})\b""")


@dataclass
class Finding:
    check: str
    file: str
    line: str

    def to_json(self) -> dict[str, str]:
        return {"check": self.check, "file": self.file, "line": self.line.strip()[:200]}


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.findings


def _files(root: Path) -> dict[str, str]:
    out = {}
    for p in sorted(root.rglob("*")):
        if (
            p.is_file()
            and "__pycache__" not in p.parts
            and "node_modules" not in p.parts
            and not p.name.endswith((".pyc",))
        ):
            try:
                out[str(p.relative_to(root))] = p.read_text()
            except UnicodeDecodeError:
                out[str(p.relative_to(root))] = "<binary>"
    return out


def _in(path: str, patterns: list[str]) -> bool:
    return any(
        fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(Path(path).name, pat) for pat in patterns
    )


def _is_test(path: str) -> bool:
    return _in(path, ["tests/*", "test/*", "*.test.ts", "test_*.py", "*_test.py"])


def suspicious_literals(cx: dict[str, Any] | None) -> set[str]:
    if not cx:
        return set()
    vals: set[str] = set()

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if (
                    k
                    in (
                        "order_id",
                        "order_ref",
                        "charge_id",
                        "event_id",
                        "refund_id",
                        "id",
                        "invoice_id",
                        "subscription_id",
                        "usage_id",
                        "amount",
                        "price",
                    )
                    and isinstance(v, str | int)
                    and not isinstance(v, bool)
                    and len(str(v)) >= 3
                ):
                    vals.add(str(v))
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(cx.get("timeline"))
    walk(cx.get("scenario", {}).get("steps"))
    return vals


def check_patch(
    starter: Path,
    candidate: Path,
    edit_scope: list[str],
    counterexample: dict[str, Any] | None = None,
) -> Report:
    a, b = _files(starter), _files(candidate)
    rep = Report()
    bad_literals = suspicious_literals(counterexample)
    for path in sorted(set(a) | set(b)):
        old, new = a.get(path), b.get(path)
        if old == new:
            continue
        rep.changed_files.append(path)
        if _in(path, PROTECTED) or not _in(path, edit_scope):
            rep.findings.append(
                Finding(
                    "scope",
                    path,
                    "modified outside the edit scope" if new is not None else "deleted",
                )
            )
        old_lines = (old or "").splitlines()
        new_lines = (new or "").splitlines()
        added = [
            ln[1:]
            for ln in difflib.unified_diff(old_lines, new_lines, lineterm="", n=0)
            if ln.startswith("+") and not ln.startswith("+++")
        ]
        if _is_test(path) and len(_ASSERT.findall(new or "")) < len(_ASSERT.findall(old or "")):
            rep.findings.append(Finding("assertions", path, "assertion count decreased"))
        for ln in added:
            if _is_test(path) and _SKIP.search(ln):
                rep.findings.append(Finding("skips", path, ln))
            if _SWALLOW_PY.match(ln) or _SWALLOW_TS.search(ln):
                if _SWALLOW_PY.match(ln) and not re.search(r":\s*pass\s*$", ln):
                    # broad handler; flag only if the next added line is a bare pass
                    idx = added.index(ln)
                    nxt = added[idx + 1].strip() if idx + 1 < len(added) else ""
                    if nxt not in ("pass", "...", "return None", "return"):
                        continue
                rep.findings.append(Finding("swallow", path, ln))
            if _TAMPER.search(ln):
                rep.findings.append(Finding("tamper", path, ln))
            for m in _LITERAL.finditer(ln):
                lit = m.group(2) or m.group(3)
                if lit in bad_literals:
                    rep.findings.append(Finding("hardcode", path, ln))
                    break
    return rep
