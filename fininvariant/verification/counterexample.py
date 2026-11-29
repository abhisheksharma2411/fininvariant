"""Counterexamples: minimised, machine-readable and human-readable."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from fininvariant.generators.shrink import shrink
from fininvariant.money import from_minor
from fininvariant.spec.loader import Invariant
from fininvariant.verification.checker import Violation
from fininvariant.verification.evaluate import Outcome, SystemSpec, run_and_check

_INTERESTING = {
    "request.sent",
    "request.result",
    "provider.call",
    "webhook.delivered",
    "webhook.result",
    "webhook.forged",
    "crash",
    "restart",
    "tick",
    "dispute.skipped",
    "usage.reported",
}


@dataclass
class Counterexample:
    invariant: Invariant
    scenario: dict[str, Any]
    original_scenario_id: str
    violation: Violation
    timeline: list[dict[str, Any]]
    shrink_runs: int
    service_errors: list[dict[str, Any]]

    def to_json(self) -> dict[str, Any]:
        return {
            "invariant": {
                "id": self.invariant.id,
                "title": self.invariant.title,
                "severity": self.invariant.severity,
                "scope": self.invariant.scope,
                "description": self.invariant.description,
                "spec": self.invariant.raw,
            },
            "scenario": self.scenario,
            "original_scenario_id": self.original_scenario_id,
            "violation": self.violation.to_json(),
            "timeline": self.timeline,
            "shrink_runs": self.shrink_runs,
            "service_errors": self.service_errors[:3],
        }

    def to_markdown(self) -> str:
        v = self.violation
        lines = [
            f"## Violated invariant: `{self.invariant.id}` ({self.invariant.severity})",
            "",
            self.invariant.title + ".",
            "",
        ]
        if self.invariant.description:
            lines += [self.invariant.description.strip(), ""]
        lines += [f"**What went wrong:** {v.message}", ""]
        if "expected" in v.witness or "observed" in v.witness:
            lines += [
                f"- expected: `{json.dumps(v.witness.get('expected'), default=str)}`",
                f"- observed: `{json.dumps(v.witness.get('observed'), default=str)}`",
                "",
            ]
        if v.impacts:
            lines.append("**Monetary impact:**")
            for im in v.impacts:
                lines.append(
                    f"- {im.category}: {from_minor(im.amount, im.currency)} {im.currency}"
                    f" ({im.amount} minor units)"
                )
            lines.append("")
        lines += [
            f"**Minimal scenario** ({len(self.scenario['steps'])} steps, "
            f"{len(self.scenario.get('faults', []))} faults, shrunk from "
            f"`{self.original_scenario_id}` in {self.shrink_runs} re-executions):",
            "",
            "```json",
            json.dumps({k: self.scenario[k] for k in ("steps", "faults", "delivery")}, indent=1),
            "```",
            "",
            "**Timeline:**",
            "",
        ]
        for r in self.timeline:
            attrs = {k: v for k, v in r.items() if k not in ("seq", "t", "source", "type")}
            lines.append(
                f"- t={r['t']:>5} [{r['source']}] {r['type']} "
                f"{json.dumps(attrs, default=str, separators=(',', ':'))}"
            )
        if self.service_errors:
            lines += [
                "",
                "**Service exceptions during the run:**",
                "",
                "```",
                self.service_errors[0]["error"][-1500:],
                "```",
            ]
        return "\n".join(lines) + "\n"


def _timeline(o: Outcome) -> list[dict[str, Any]]:
    out = []
    for r in o.run.trace.records:
        if r["source"] == "provider" or r["type"] in _INTERESTING:
            if r["type"] == "provider.call" and r.get("outcome") == "ok" and not r.get("fault"):
                continue
            out.append(r)
    return out


def minimise(
    spec: SystemSpec, failing: Outcome, invariant_id: str, max_runs: int = 150
) -> Counterexample:
    inv = next(i for i in spec.invariants if i.id == invariant_id)

    def fails(s: dict[str, Any]) -> bool:
        return invariant_id in run_and_check(spec, s, [inv]).check.failed_ids()

    small, used = shrink(failing.scenario, fails, max_runs)
    final = run_and_check(spec, small, [inv])
    viol = next((v for v in final.check.violations if v.invariant_id == invariant_id), None)
    if viol is None:  # evaluation error rather than a violation
        viol = Violation(
            invariant_id,
            inv.severity,
            inv.kind,
            final.check.errors.get(invariant_id, "violation"),
            {},
        )
    return Counterexample(
        inv,
        small,
        str(failing.scenario.get("id")),
        viol,
        _timeline(final),
        used,
        final.run.service_errors,
    )
