"""Repair packages: what a repair agent is shown about a failure.

Three information conditions are the independent variable of RQ2/RQ7:

* ``raw_log``          the unshrunk failing scenario and the raw trace records,
                       with the checker's one-line verdict (a "failing test log");
* ``counterexample``   the minimised scenario, timeline, expected vs observed;
* ``full``             counterexample + the invariant specification, monetary
                       impact, localised code slices, provider semantics, and the
                       permitted edit scope.

Every condition is rendered from the same underlying evidence, so differences
in repair outcomes are attributable to presentation, not to information the
harness withheld by accident.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fininvariant.repair.localize import Slice, localize
from fininvariant.verification.counterexample import Counterexample
from fininvariant.verification.evaluate import Outcome

CONDITIONS = ("raw_log", "counterexample", "full")


@dataclass
class RepairPackage:
    condition: str
    task_id: str
    requirement: str
    edit_scope: list[str]
    invariant_id: str
    counterexample: dict[str, Any]
    raw_failure: dict[str, Any]
    slices: list[Slice] = field(default_factory=list)
    provider_notes: str = ""

    def to_json(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "condition": self.condition,
            "task_id": self.task_id,
            "edit_scope": self.edit_scope,
            "requirement": self.requirement,
        }
        if self.condition == "raw_log":
            base["failure"] = self.raw_failure
        else:
            cx = dict(self.counterexample)
            if self.condition == "counterexample":
                cx["invariant"] = {"id": cx["invariant"]["id"], "title": cx["invariant"]["title"]}
                cx["violation"] = {k: v for k, v in cx["violation"].items() if k != "impacts"}
            base["counterexample"] = cx
            if self.condition == "full":
                base["code_slices"] = [s.__dict__ for s in self.slices]
                base["provider_semantics"] = self.provider_notes
        return base

    def render(self, cx_markdown: str = "") -> str:
        """The prompt text handed to a repair agent."""
        head = [
            f"# Repair task {self.task_id}",
            "",
            "You are fixing a billing/payment service. Change only files matching the edit "
            f"scope {self.edit_scope}. Do not modify tests, invariants, or harness files; "
            "patches that delete assertions, skip tests, swallow exceptions or hard-code values "
            "from the failure are rejected automatically.",
            "",
            "## Requirement",
            "",
            self.requirement.strip(),
            "",
        ]
        if self.condition == "raw_log":
            body = [
                "## Failing check output",
                "",
                "```json",
                json.dumps(self.raw_failure, indent=1, default=str)[:60000],
                "```",
            ]
        else:
            body = [cx_markdown]
            if self.condition == "full":
                body += ["## Likely relevant code (lexical localisation, may be wrong)", ""]
                for s in self.slices:
                    body += [
                        f"### {s.file}:{s.start}-{s.end} `{s.name}` (score {s.score})",
                        "",
                        "```",
                        s.source,
                        "```",
                        "",
                    ]
                if self.provider_notes:
                    body += ["## Provider semantics", "", self.provider_notes]
        return "\n".join(head + body) + "\n"


def build(
    condition: str,
    task_id: str,
    requirement: str,
    edit_scope: list[str],
    repo: Path,
    failing: Outcome,
    cx: Counterexample,
    provider_notes: str = "",
) -> RepairPackage:
    if condition not in CONDITIONS:
        raise ValueError(f"unknown condition {condition!r}")
    v = next((v for v in failing.check.violations if v.invariant_id == cx.invariant.id), None)
    raw = {
        "scenario": failing.scenario,
        "verdict": v.message if v else failing.check.errors.get(cx.invariant.id, "failed"),
        "records": failing.run.trace.records,
        "service_errors": failing.run.service_errors[:3],
    }
    cxj = cx.to_json()
    files = [
        str(p.relative_to(repo))
        for p in sorted(repo.rglob("*"))
        if p.is_file() and any(p.match(g) for g in edit_scope)
    ]
    slices = localize(repo, files, cxj) if condition == "full" else []
    return RepairPackage(
        condition,
        task_id,
        requirement,
        edit_scope,
        cx.invariant.id,
        cxj,
        raw,
        slices,
        provider_notes,
    )
