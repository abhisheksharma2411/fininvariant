"""Provenance stamped into every result file."""

from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
# Outputs are excluded: a run writing its own results must not mark later
# results in the same batch as coming from a dirty tree.
OUTPUT_DIRS = ("experiments/raw/", "experiments/processed/", "paper/", "private/")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def parse_porcelain_z(out: str) -> list[str]:
    """Paths from ``git status --porcelain -z``. Each record is ``XY path``;
    a rename or copy is followed by one more record holding the source path.
    Never strip the output: the status column can start with a space."""
    records = out.split("\0")
    paths: list[str] = []
    i = 0
    while i < len(records):
        rec = records[i]
        if len(rec) > 3:
            paths.append(rec[3:])
            if rec[0] in "RC":
                i += 1
        i += 1
    return paths


def dirty_inputs() -> list[str]:
    out = subprocess.run(
        ["git", "status", "--porcelain", "-z"], cwd=ROOT, capture_output=True, text=True
    ).stdout
    return [p for p in parse_porcelain_z(out) if not p.startswith(OUTPUT_DIRS)]


PRIVATE_INPUTS = ("reference", "families", "tasks", "heldout", "salts.json")
CACHE_PARTS = {"__pycache__", ".pytest_cache", "node_modules"}


def private_inputs_sha256(root: Path = ROOT / "private") -> str | None:
    """One digest over the git-ignored inputs results depend on (reference
    patches, family bases, task definitions, held-out bundles, salt). None
    when they are absent. ``private/`` is excluded from ``dirty_inputs``, so
    this is what ties a result to the exact private material used."""
    if not root.exists():
        return None
    h = hashlib.sha256()
    for name in PRIVATE_INPUTS:
        base = root / name
        files = [base] if base.is_file() else sorted(base.rglob("*")) if base.exists() else []
        for f in files:
            rel = f.relative_to(root)
            if f.is_file() and not CACHE_PARTS.intersection(rel.parts) and f.suffix != ".pyc":
                h.update(str(rel).encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def provenance() -> dict[str, Any]:
    import fininvariant

    node = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    return {
        "commit": _git("rev-parse", "HEAD") or "unversioned",
        "dirty_inputs": dirty_inputs(),
        "private_inputs_sha256": private_inputs_sha256(),
        "fininvariant_version": fininvariant.__version__,
        "python": sys.version.split()[0],
        "node": node or None,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
