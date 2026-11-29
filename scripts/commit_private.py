"""Record sha256 commitments for private material that results depend on.

Adds to benchmark/test_metadata/commitments.json:
  reference_commitments   sha256 of each private/reference/<task>.patch
  family_commitments      sha256 of each private/families/<family>/ tree
                          (same hashing as held-out bundles)

Publishing the files later lets anyone check them against these hashes.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / "private"
SKIP = {"__pycache__", ".pytest_cache", "node_modules"}


def tree_hash(root: Path) -> str:
    """sha256 over (relative path, NUL, bytes, NUL) of every file, sorted by
    path, skipping caches. Matches build_tasks.bundle_hash on clean trees."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file() and not SKIP.intersection(p.relative_to(root).parts) and p.suffix != ".pyc":
            h.update(str(p.relative_to(root)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def main() -> int:
    cpath = ROOT / "benchmark" / "test_metadata" / "commitments.json"
    data = json.loads(cpath.read_text())
    data["reference_commitments"] = {
        p.stem: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((PRIVATE / "reference").glob("*.patch"))
    }
    data["family_commitments"] = {
        d.name: tree_hash(d) for d in sorted((PRIVATE / "families").iterdir()) if d.is_dir()
    }
    cpath.write_text(json.dumps(data, indent=1) + "\n")
    print(
        f"{len(data['reference_commitments'])} reference patches, "
        f"{len(data['family_commitments'])} family bases committed"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
