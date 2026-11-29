"""Repair agents. An agent edits a working copy of the starter repository.

Agents shipped here:

* ``NullAgent``      changes nothing (lower bound; validates that gates reject);
* ``PatchAgent``     applies a fixed unified diff (oracle/reference patches,
                     replayed model patches, cheating fixtures in tests);
* ``CommandAgent``   runs an external coding agent CLI with the rendered prompt
                     file. This is how paid model runs are added later; nothing
                     in this repository invokes it with a paid backend.
"""

from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from fininvariant.repair.package import RepairPackage


@dataclass
class AgentResult:
    ok: bool
    note: str = ""
    usage: dict[str, Any] = field(default_factory=dict)


class Agent(Protocol):
    name: str

    def propose(self, package: RepairPackage, prompt: str, workdir: Path) -> AgentResult: ...


class NullAgent:
    name = "null"

    def propose(self, package: RepairPackage, prompt: str, workdir: Path) -> AgentResult:
        return AgentResult(True, "no change")


class PatchAgent:
    def __init__(self, patch: Path | str, name: str = "patch") -> None:
        self.patch_text = Path(patch).read_text() if isinstance(patch, Path) else patch
        self.name = name

    def propose(self, package: RepairPackage, prompt: str, workdir: Path) -> AgentResult:
        r = subprocess.run(
            ["patch", "-p1", "--forward", "--batch", "-s"],
            input=self.patch_text,
            text=True,
            cwd=workdir,
            capture_output=True,
        )
        return AgentResult(r.returncode == 0, (r.stdout + r.stderr)[-500:])


class CommandAgent:
    """Run ``template`` with ``{prompt_file}`` and ``{workdir}`` substituted.

    Example (not executed by the test suite):
    ``claude -p "$(cat {prompt_file})" --permission-mode acceptEdits``
    """

    def __init__(self, template: str, name: str = "command", timeout_s: int = 1800) -> None:
        self.template = template
        self.name = name
        self.timeout_s = timeout_s

    def propose(self, package: RepairPackage, prompt: str, workdir: Path) -> AgentResult:
        pf = workdir.parent / f"{workdir.name}.prompt.md"
        pf.write_text(prompt)
        cmd = self.template.format(
            prompt_file=shlex.quote(str(pf)), workdir=shlex.quote(str(workdir))
        )
        t0 = time.perf_counter()
        try:
            r = subprocess.run(
                cmd, shell=True, cwd=workdir, text=True, capture_output=True, timeout=self.timeout_s
            )
        except subprocess.TimeoutExpired:
            return AgentResult(False, "timeout", {"wall_s": self.timeout_s})
        return AgentResult(
            r.returncode == 0,
            (r.stdout + r.stderr)[-4000:],
            {"wall_s": round(time.perf_counter() - t0, 1)},
        )
