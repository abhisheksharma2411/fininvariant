"""Deterministic lexical fault localisation over the permitted edit scope.

Ranks functions by overlap between their identifiers/string literals and the
tokens of a counterexample (event types, API operations, provider methods,
field names in the violated invariant). This is an information-retrieval
baseline: cheap, explainable, and language-agnostic. It is reported as a
baseline, never as a contribution.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_STOP = {
    "self",
    "ctx",
    "return",
    "none",
    "true",
    "false",
    "def",
    "the",
    "and",
    "for",
    "not",
    "import",
    "from",
    "const",
    "let",
    "function",
    "export",
    "string",
    "number",
    "int",
    "str",
    "dict",
    "list",
    "status",
    "msg",
    "args",
    "row",
}


@dataclass
class Slice:
    file: str
    name: str
    start: int
    end: int
    score: float
    source: str


def _tokens(text: str) -> set[str]:
    out = set()
    for t in _TOKEN.findall(text):
        for part in re.split(r"_|(?<=[a-z])(?=[A-Z])", t):
            p = part.lower()
            if len(p) > 2 and p not in _STOP:
                out.add(p)
    return out


def _py_functions(path: Path) -> list[tuple[str, int, int]]:
    tree = ast.parse(path.read_text())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            out.append((node.name, node.lineno, node.end_lineno or node.lineno))
    return out


_TS_FN = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z0-9_]+)|"
    r"^\s*(?:export\s+)?const\s+([A-Za-z0-9_]+)\s*=\s*(?:async\s*)?\(",
    re.M,
)


def _ts_functions(path: Path) -> list[tuple[str, int, int]]:
    text = path.read_text()
    lines = text.splitlines()
    out = []
    for m in _TS_FN.finditer(text):
        start = text.count("\n", 0, m.start()) + 1
        depth, seen, end = 0, False, start
        for i in range(start - 1, len(lines)):
            depth += lines[i].count("{") - lines[i].count("}")
            seen = seen or "{" in lines[i]
            if seen and depth <= 0:
                end = i + 1
                break
        out.append((m.group(1) or m.group(2), start, end))
    return out


def counterexample_tokens(cx: dict[str, Any]) -> set[str]:
    inv = cx["invariant"]
    blob = json.dumps(
        [
            inv["spec"].get("property"),
            inv["id"],
            cx["violation"]["message"],
            [
                {
                    k: v
                    for k, v in r.items()
                    if k in ("type", "op", "method", "event_type", "fault", "outcome")
                }
                for r in cx["timeline"]
            ],
        ]
    )
    return _tokens(blob)


def localize(root: Path, files: list[str], cx: dict[str, Any], top_k: int = 5) -> list[Slice]:
    want = counterexample_tokens(cx)
    slices: list[Slice] = []
    for rel in files:
        p = root / rel
        if not p.exists():
            continue
        lines = p.read_text().splitlines()
        fns = _py_functions(p) if p.suffix == ".py" else _ts_functions(p)
        for name, s, e in fns:
            src = "\n".join(lines[s - 1 : e])
            have = _tokens(src)
            score = len(want & have) / (len(have) ** 0.5 or 1.0)
            slices.append(Slice(rel, name, s, e, round(score, 4), src))
    slices.sort(key=lambda x: (-x.score, x.file, x.start))
    return slices[:top_k]
