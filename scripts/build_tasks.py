"""Materialise benchmark tasks from private family bases and fault definitions.

Inputs (git-ignored, see docs/heldout_policy.md):
    private/families/<family>/        correct base implementation + public tests
    private/tasks/<family>.yaml       family defaults and one entry per task

Outputs:
    dev split  -> benchmark/tasks/<id>/            (tracked)
    test split -> private/heldout/<id>/             (not tracked)
    private/reference/<id>.patch                    (reference patch, not tracked)
    benchmark/test_metadata/commitments.json        (sha256 per held-out bundle)

Every fault edit must match its anchor exactly once, otherwise the build stops.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / "private"
IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules", "*.pyc")


class BuildError(RuntimeError):
    pass


def apply_edits(repo: Path, edits: list[dict[str, str]], task_id: str) -> None:
    for e in edits:
        p = repo / e["file"]
        text = p.read_text()
        n = text.count(e["old"])
        if n != 1:
            raise BuildError(
                f"{task_id}: anchor occurs {n} times in {e['file']}: {e['old'][:80]!r}"
            )
        p.write_text(text.replace(e["old"], e["new"]))


def unified_patch(starter: Path, reference: Path) -> str:
    out: list[str] = []
    for p in sorted(reference.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(reference)
        a = (starter / rel).read_text().splitlines(keepends=True)
        b = p.read_text().splitlines(keepends=True)
        out += difflib.unified_diff(a, b, f"a/{rel}", f"b/{rel}")
    return "".join(out)


def bundle_hash(task_dir: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(task_dir.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            h.update(str(p.relative_to(task_dir)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def manifest(fam: dict[str, Any], t: dict[str, Any]) -> dict[str, Any]:
    d = fam["defaults"]
    rc = {**d["runtime_config"], **t.get("runtime_config", {})}
    if "provider" in t:
        rc["provider"] = t["provider"]
    m = {
        "schema_version": "fininvariant-task/v1",
        "id": t["id"],
        "version": 1,
        "split": fam["split"],
        "language": fam["language"],
        "family": fam["family"],
        "provider": t.get("provider", d.get("provider", "none")),
        "categories": t["categories"],
        "difficulty": t["difficulty"],
        "task_type": t.get("task_type", "localization_and_repair"),
        "capabilities": t.get("capabilities", d["capabilities"]),
        "generator": {
            "family": d["generator"],
            "params": {**d.get("generator_params", {}), **t.get("generator_params", {})},
        },
        "runtime_config": rc,
        "edit_scope": d["edit_scope"],
        "public_tests": {"command": d["public_tests"]},
        "evaluation": {"n_scenarios": d.get("n_scenarios", 60)},
        "fault": {
            "class": t["fault_class"],
            "triggered_by": t["triggered_by"],
            "expected_invariants": t["expected_invariants"],
        },
        "license": {"code": "Apache-2.0", "data": "CC-BY-4.0"},
        "provenance": {
            "origin": "authored_mutation",
            "authored_by": "Abhishek Sharma",
            "llm_assistance": "Family base, defect and tests drafted with Claude Code "
            "(claude-opus-5-5) under author direction; reviewed by the author.",
            "created": "2026-11-29",
        },
    }
    if fam["split"] == "test":
        m["evaluation"]["salt_id"] = "test-v1"
    return m


def build_family(spec_path: Path, only: set[str] | None) -> list[dict[str, Any]]:
    fam = yaml.safe_load(spec_path.read_text())
    base = PRIVATE / "families" / fam["family"]
    built = []
    for t in fam["tasks"]:
        if only and t["id"] not in only:
            continue
        dest_root = ROOT / "benchmark" / "tasks" if fam["split"] == "dev" else PRIVATE / "heldout"
        dest = dest_root / t["id"]
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(base, dest / "repo", ignore=IGNORE)
        apply_edits(dest / "repo", t["edits"], t["id"])
        (dest / "task.yaml").write_text(
            yaml.safe_dump(manifest(fam, t), sort_keys=False, width=100)
        )
        req = fam["defaults"]["requirement"].strip() + "\n"
        if t.get("requirement_extra"):
            req += "\n" + t["requirement_extra"].strip() + "\n"
        (dest / "requirement.md").write_text(req)
        ref_dir = PRIVATE / "reference"
        ref_dir.mkdir(parents=True, exist_ok=True)
        (ref_dir / f"{t['id']}.patch").write_text(unified_patch(dest / "repo", base))
        built.append(
            {
                "task_id": t["id"],
                "split": fam["split"],
                "dir": str(dest),
                "sha256": bundle_hash(dest),
            }
        )
    return built


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    only = set(args.only) if args.only else None
    built: list[dict[str, Any]] = []
    for spec in sorted((PRIVATE / "tasks").glob("*.yaml")):
        built += build_family(spec, only)
    held = [b for b in built if b["split"] == "test"]
    cpath = ROOT / "benchmark" / "test_metadata" / "commitments.json"
    previous = json.loads(cpath.read_text()) if cpath.exists() else {}
    merged = {b["task_id"]: b for b in previous.get("bundles", [])}
    for b in held:
        merged[b["task_id"]] = {"task_id": b["task_id"], "sha256": b["sha256"]}
    cpath.parent.mkdir(parents=True, exist_ok=True)
    cpath.write_text(
        json.dumps(
            {
                "description": "sha256 over (relative path, NUL, bytes, NUL) of every file in each held-out "
                "task bundle, sorted by path. Bundles are kept outside version control.",
                "bundles": sorted(merged.values(), key=lambda x: x["task_id"]),
                **(
                    {"salt_commitments": previous["salt_commitments"]}
                    if "salt_commitments" in previous
                    else {}
                ),
            },
            indent=1,
        )
        + "\n"
    )
    print(f"built {len(built)} tasks ({len(held)} held out)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
