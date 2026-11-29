"""Run a system under test over generated scenarios and judge every invariant."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from fininvariant.generators.scenarios import TRANSFORMS, Scenario, generate
from fininvariant.runtime.harness import RunResult, run_scenario
from fininvariant.spec.loader import Invariant, load_dir
from fininvariant.trace import Trace
from fininvariant.verification.checker import Checker, CheckResult


@dataclass
class SystemSpec:
    """Everything needed to exercise one service."""

    language: str
    service_dir: Path
    config: dict[str, Any]
    invariants: list[Invariant]
    generator: str
    generator_params: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_files(
        cls,
        service_dir: Path,
        config_path: Path,
        invariant_dir: Path,
        only: list[str] | None = None,
    ) -> SystemSpec:
        cfg = yaml.safe_load(config_path.read_text())
        invs = load_dir(invariant_dir)
        caps = set(cfg["capabilities"])
        chosen = [i for i in invs.values() if i.applies_to(caps) and (only is None or i.id in only)]
        return cls(
            cfg["language"],
            service_dir,
            cfg["runtime_config"],
            chosen,
            cfg["generator"]["family"],
            cfg["generator"].get("params", {}),
        )


@dataclass
class Outcome:
    scenario: Scenario
    run: RunResult
    check: CheckResult

    @property
    def passed(self) -> bool:
        return self.check.passed and self.run.protocol_failure is None


def run_and_check(
    spec: SystemSpec, scenario: Scenario, invariants: list[Invariant] | None = None
) -> Outcome:
    invs = spec.invariants if invariants is None else invariants
    cache: dict[str, Trace] = {}

    def rerun(relation: str) -> Trace:
        if relation not in cache:
            cache[relation] = run_scenario(
                spec.language, spec.service_dir, spec.config, TRANSFORMS[relation](scenario)
            ).trace
        return cache[relation]

    run = run_scenario(spec.language, spec.service_dir, spec.config, scenario)
    check = Checker(invs, rerun=rerun).check(run.trace)
    return Outcome(scenario, run, check)


@dataclass
class EvalReport:
    outcomes: list[Outcome]

    @property
    def passed(self) -> bool:
        return all(o.passed for o in self.outcomes)

    def failing(self) -> list[Outcome]:
        return [o for o in self.outcomes if not o.passed]

    def per_invariant(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = defaultdict(lambda: {"checked": 0, "failed": 0})
        for o in self.outcomes:
            failed = o.check.failed_ids()
            for iid in o.check.checked:
                out[iid]["checked"] += 1
                out[iid]["failed"] += int(iid in failed)
        return dict(out)

    def impacts(self) -> dict[str, dict[str, int]]:
        """category -> currency -> total minor units, summed over scenarios."""
        tot: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for o in self.outcomes:
            for v in o.check.violations:
                for im in v.impacts:
                    tot[im.category][im.currency] += im.amount
        return {k: dict(v) for k, v in tot.items()}

    def impacts_once(self) -> dict[str, dict[str, int]]:
        """category -> currency -> minor units, counting each scenario's money
        once per category. Several invariants can book the same error (an
        invoice whose tax is wrong also has a wrong total); within one scenario
        and one (category, currency) cell this keeps the largest single
        invariant's amount instead of the sum. Distinct errors booked by
        different invariants are therefore under-counted: a lower bound."""
        tot: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for o in self.outcomes:
            cell: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for v in o.check.violations:
                for im in v.impacts:
                    cell[(im.category, im.currency)][v.invariant_id] += im.amount
            for (cat, cur), per_inv in cell.items():
                tot[cat][cur] += max(per_inv.values())
        return {k: dict(v) for k, v in tot.items()}

    def summary(self) -> dict[str, Any]:
        return {
            "scenarios": len(self.outcomes),
            "failing_scenarios": len(self.failing()),
            "protocol_failures": sum(1 for o in self.outcomes if o.run.protocol_failure),
            "service_exceptions": sum(len(o.run.service_errors) for o in self.outcomes),
            "per_invariant": self.per_invariant(),
            "impact_minor_units": self.impacts(),
            "impact_minor_units_once": self.impacts_once(),
            "duplicate_charges": sum(
                v.witness.get("count", 1) - 1
                for o in self.outcomes
                for v in o.check.violations
                if v.invariant_id == "no_duplicate_charge"
            ),
            "divergence_seconds": sum(
                sum(o.check.divergence_seconds.values()) for o in self.outcomes
            ),
        }


def evaluate(spec: SystemSpec, seeds: list[int]) -> EvalReport:
    return EvalReport(
        [run_and_check(spec, generate(spec.generator, s, spec.generator_params)) for s in seeds]
    )
