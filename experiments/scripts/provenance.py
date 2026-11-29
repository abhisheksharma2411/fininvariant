"""Provenance stamped into every result file."""

from __future__ import annotations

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


def provenance() -> dict[str, Any]:
    import fininvariant

    node = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    return {
        "commit": _git("rev-parse", "HEAD") or "unversioned",
        "dirty_inputs": dirty_inputs(),
        "fininvariant_version": fininvariant.__version__,
        "python": sys.version.split()[0],
        "node": node or None,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
