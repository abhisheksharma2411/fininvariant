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


def dirty_inputs() -> list[str]:
    lines = _git("status", "--porcelain").splitlines()
    paths = [ln[3:] for ln in lines if ln.strip()]
    return [p for p in paths if not p.startswith(OUTPUT_DIRS)]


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
