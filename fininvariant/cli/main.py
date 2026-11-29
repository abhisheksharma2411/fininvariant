"""``fininvariant`` command line.

fininvariant validate                      validate every invariant and task manifest
fininvariant check  <task_dir> [--seeds N] run the invariant suite on a task's repo
fininvariant demo   [--out DIR]            end-to-end demonstration
fininvariant repair <task_dir> --agent null|patch:<file>|cmd:<template> [--condition C]
fininvariant score  <task_dir> [--repo DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from fininvariant.tasks import INVARIANTS, ROOT, Task, all_tasks


def _validate(_: argparse.Namespace) -> int:
    from fininvariant.spec.loader import load_dir

    invs = load_dir(INVARIANTS)
    print(f"invariants: {len(invs)} valid")
    tasks = [*all_tasks(), Task.load(ROOT / "examples" / "demo-checkout")]
    for t in tasks:
        t.invariants()
    print(f"tasks: {len(tasks)} valid manifests")
    return 0


def _check(a: argparse.Namespace) -> int:
    from fininvariant.verification.evaluate import evaluate

    task = Task.load(Path(a.task))
    rep = evaluate(task.system(Path(a.repo) if a.repo else None), task.discovery_seeds(a.seeds))
    print(json.dumps(rep.summary(), indent=1))
    return 0 if rep.passed else 1


def _agent(spec: str):  # type: ignore[no-untyped-def]
    from fininvariant.repair.agents import CommandAgent, NullAgent, PatchAgent

    if spec == "null":
        return NullAgent()
    if spec.startswith("patch:"):
        return PatchAgent(Path(spec[6:]), name=f"patch:{Path(spec[6:]).name}")
    if spec.startswith("cmd:"):
        return CommandAgent(spec[4:])
    raise SystemExit(f"unknown agent {spec!r}")


def _repair(a: argparse.Namespace) -> int:
    from fininvariant.repair.loop import repair

    task = Task.load(Path(a.task))
    out = Path(a.out or tempfile.mkdtemp(prefix="fininv-repair-"))
    out.mkdir(parents=True, exist_ok=True)
    traj = repair(task, _agent(a.agent), a.condition, out, max_iters=a.iters)
    print(json.dumps({k: traj[k] for k in ("task", "agent", "condition", "accepted", "wall_s")}))
    print(f"trajectory: {out / 'trajectory.json'}")
    return 0 if traj["accepted"] else 1


def _score(a: argparse.Namespace) -> int:
    from fininvariant.scoring.score import score_repo

    task = Task.load(Path(a.task))
    s = score_repo(task, Path(a.repo) if a.repo else None, a.n)
    print(json.dumps(s.__dict__, indent=1, default=str))
    return 0 if s.strict_pass else 1


def _demo(a: argparse.Namespace) -> int:
    from fininvariant.demo import run_demo

    return run_demo(Path(a.out) if a.out else None)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fininvariant")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate").set_defaults(fn=_validate)
    c = sub.add_parser("check")
    c.add_argument("task")
    c.add_argument("--repo")
    c.add_argument("--seeds", type=int, default=40)
    c.set_defaults(fn=_check)
    d = sub.add_parser("demo")
    d.add_argument("--out")
    d.set_defaults(fn=_demo)
    r = sub.add_parser("repair")
    r.add_argument("task")
    r.add_argument("--agent", required=True)
    r.add_argument("--condition", default="full", choices=["raw_log", "counterexample", "full"])
    r.add_argument("--iters", type=int, default=3)
    r.add_argument("--out")
    r.set_defaults(fn=_repair)
    s = sub.add_parser("score")
    s.add_argument("task")
    s.add_argument("--repo")
    s.add_argument("--n", type=int)
    s.set_defaults(fn=_score)
    args = p.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
