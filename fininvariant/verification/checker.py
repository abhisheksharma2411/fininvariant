"""Deterministic evaluation of invariants over a trace.

No language model is involved anywhere in this module. Every verdict is a
function of the trace, the specification and the task configuration.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any

from fininvariant.reference_model.registry import MODELS
from fininvariant.spec.expr import ExprError, evaluate
from fininvariant.spec.loader import Invariant
from fininvariant.trace import Snapshot, Trace

Rerun = Callable[[str], Trace]


@dataclass
class Impact:
    currency: str
    amount: int
    category: str


@dataclass
class Violation:
    invariant_id: str
    severity: str
    kind: str
    message: str
    witness: dict[str, Any]
    impacts: list[Impact] = field(default_factory=list)
    t: int | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CheckResult:
    violations: list[Violation]
    checked: list[str]
    skipped: list[str]
    errors: dict[str, str]
    divergence_seconds: dict[str, int]

    @property
    def passed(self) -> bool:
        return not self.violations and not self.errors

    def failed_ids(self) -> set[str]:
        return {v.invariant_id for v in self.violations} | set(self.errors)


def _as_int(x: Any) -> int:
    if isinstance(x, bool):
        raise ExprError("boolean where an amount was expected")
    if isinstance(x, int):
        return x
    if isinstance(x, Decimal) and x == x.to_integral_value():
        return int(x)
    if isinstance(x, str) and x.lstrip("-").isdigit():
        return int(x)
    raise ExprError(f"amount is not an integer number of minor units: {x!r}")


def _match(rec: dict[str, Any], event: str, where: dict[str, Any], current: Any) -> bool:
    if rec.get("type") != event or rec.get("source") != where.get("source", "provider"):
        return False
    for k, v in where.items():
        if k == "source":
            continue
        want = current if v == "$current" else v
        if rec.get(k) != want:
            return False
    return True


def _rows(snap: Snapshot, source: str, table: str) -> dict[str, dict[str, Any]]:
    tables = snap.local if source == "local" else snap.provider
    return tables.get(table, {})


def _snaps(trace: Trace, at: str) -> list[Snapshot]:
    if at == "every_snapshot":
        return trace.snapshots
    return [trace.final] if trace.snapshots else []


class Checker:
    def __init__(self, invariants: Iterable[Invariant], rerun: Rerun | None = None) -> None:
        self.invariants = list(invariants)
        self.rerun = rerun

    def check(self, trace: Trace) -> CheckResult:
        violations: list[Violation] = []
        errors: dict[str, str] = {}
        divergence: dict[str, int] = {}
        checked, skipped = [], []
        for inv in self.invariants:
            if inv.kind == "metamorphic" and self.rerun is None:
                skipped.append(inv.id)
                continue
            try:
                found = getattr(self, f"_k_{inv.kind}")(inv, trace)
            except ExprError as exc:
                # An evaluation error inside an assertion is a verdict about the
                # system (it produced a malformed value), recorded separately.
                errors[inv.id] = f"evaluation error: {exc}"
                checked.append(inv.id)
                continue
            violations.extend(found)
            checked.append(inv.id)
            if inv.kind == "cross":
                divergence[inv.id] = self._divergence(inv, trace)
        return CheckResult(violations, checked, skipped, errors, divergence)

    # -- event-log properties -------------------------------------------------

    def _groups(self, inv: Invariant, trace: Trace, events: list[str]) -> list[Any]:
        if not inv.for_each:
            return [None]
        seen: dict[Any, None] = {}
        for r in trace.records:
            if r.get("source") == "provider" and r.get("type") in events and inv.for_each in r:
                seen.setdefault(r[inv.for_each], None)
        return list(seen)

    def _k_count(self, inv: Invariant, trace: Trace) -> list[Violation]:
        b = inv.body
        out = []
        for g in self._groups(inv, trace, [b["event"]]):
            recs = [r for r in trace.records if _match(r, b["event"], b.get("where", {}), g)]
            n = len(recs)
            bad = (
                ("lte" in b and n > b["lte"])
                or ("gte" in b and n < b["gte"])
                or ("eq" in b and n != b["eq"])
            )
            if not bad:
                continue
            impacts: list[Impact] = []
            if inv.impact["type"] == "duplicate_amount" and "lte" in b:
                extra = recs[b["lte"] :]
                cf = inv.impact.get("currency_field", "currency")
                per: dict[str, int] = defaultdict(int)
                for r in extra:
                    per[r[cf]] += _as_int(r[inv.impact["amount_field"]])
                impacts = [
                    Impact(c, a, inv.impact.get("category", "duplicate_charge"))
                    for c, a in per.items()
                ]
            bound = next(f"{k} {b[k]}" for k in ("lte", "gte", "eq") if k in b)
            out.append(
                Violation(
                    inv.id,
                    inv.severity,
                    inv.kind,
                    f"{n} x {b['event']} for {inv.for_each}={g!r}; expected {bound}",
                    {
                        "group": g,
                        "count": n,
                        "records": [r["seq"] for r in recs],
                        "expected": bound,
                        "observed": n,
                    },
                    impacts,
                    recs[-1]["t"] if recs else None,
                )
            )
        return out

    def _agg(self, agg: dict[str, Any], trace: Trace, g: Any) -> tuple[int, list[dict[str, Any]]]:
        recs = [r for r in trace.records if _match(r, agg["event"], agg.get("where", {}), g)]
        return sum(_as_int(r[agg["sum"]]) for r in recs), recs

    def _k_sum_compare(self, inv: Invariant, trace: Trace) -> list[Violation]:
        b = inv.body
        events = [b["left"]["event"]] + (
            [b["right"]["event"]] if isinstance(b["right"], dict) else []
        )
        out = []
        for g in self._groups(inv, trace, events):
            ls, lrecs = self._agg(b["left"], trace, g)
            if isinstance(b["right"], dict):
                rs, rrecs = self._agg(b["right"], trace, g)
            else:
                rs, rrecs = int(b["right"]), []
            ok = {"lte": ls <= rs, "eq": ls == rs, "gte": ls >= rs}[b["op"]]
            if ok:
                continue
            impacts = []
            if inv.impact["type"] == "excess_amount" and (lrecs or rrecs):
                cur = (lrecs or rrecs)[0].get(inv.impact.get("currency_field", "currency"), "XXX")
                impacts = [Impact(cur, abs(ls - rs), inv.impact.get("category", "revenue_leakage"))]
            out.append(
                Violation(
                    inv.id,
                    inv.severity,
                    inv.kind,
                    f"sum({b['left']['sum']}) over {b['left']['event']} = {ls}, "
                    f"expected {b['op']} {rs} for {inv.for_each}={g!r}",
                    {
                        "group": g,
                        "left": ls,
                        "right": rs,
                        "records": [r["seq"] for r in lrecs + rrecs],
                        "expected": f"{b['op']} {rs}",
                        "observed": ls,
                    },
                    impacts,
                    (lrecs[-1]["t"] if lrecs else None),
                )
            )
        return out

    # -- state properties -----------------------------------------------------

    def _impact_expr(self, inv: Invariant, env: dict[str, Any]) -> list[Impact]:
        imp = inv.impact
        if imp["type"] != "expression":
            return []
        amount = _as_int(evaluate(imp["amount"], env))
        if amount == 0:
            return []
        if "positive" in imp and "negative" in imp:
            cat = imp["positive"] if amount > 0 else imp["negative"]
        else:
            cat = imp["category"]
        return [Impact(str(evaluate(imp["currency"], env)), abs(amount), cat)]

    def _k_state(self, inv: Invariant, trace: Trace) -> list[Violation]:
        b = inv.body
        src = b.get("source", "local")
        out: list[Violation] = []
        reported: set[str] = set()
        for snap in _snaps(trace, b.get("at", "final")):
            for key, row in sorted(_rows(snap, src, b["table"]).items()):
                env = {
                    "row": row,
                    "config": trace.config,
                    "provider": snap.provider,
                    "local": snap.local,
                }
                if "where" in b and not evaluate(b["where"], env):
                    continue
                if evaluate(b["assert"], env) or key in reported:
                    continue
                reported.add(key)
                out.append(
                    Violation(
                        inv.id,
                        inv.severity,
                        inv.kind,
                        f"{src}.{b['table']}[{key}] violates assertion",
                        {"table": b["table"], "key": key, "row": row, "snapshot_seq": snap.seq},
                        self._impact_expr(inv, env),
                        snap.t,
                    )
                )
        return out

    def _k_group(self, inv: Invariant, trace: Trace) -> list[Violation]:
        b = inv.body
        src = b.get("source", "local")
        out: list[Violation] = []
        reported: set[Any] = set()
        for snap in _snaps(trace, b.get("at", "final")):
            groups: dict[Any, list[dict[str, Any]]] = defaultdict(list)
            for _, row in sorted(_rows(snap, src, b["table"]).items()):
                if "where" in b and not evaluate(b["where"], {"row": row, "config": trace.config}):
                    continue
                groups[row.get(b["group_by"])].append(row)
            for key, rows in groups.items():
                env = {
                    "group": rows,
                    "key": key,
                    "config": trace.config,
                    "provider": snap.provider,
                    "local": snap.local,
                }
                if evaluate(b["assert"], env) or key in reported:
                    continue
                reported.add(key)
                out.append(
                    Violation(
                        inv.id,
                        inv.severity,
                        inv.kind,
                        f"{src}.{b['table']} group {b['group_by']}={key!r} violates assertion",
                        {"table": b["table"], "group": key, "rows": rows, "snapshot_seq": snap.seq},
                        self._impact_expr(inv, env),
                        snap.t,
                    )
                )
        return out

    def _k_transitions(self, inv: Invariant, trace: Trace) -> list[Violation]:
        b = inv.body
        src = b.get("source", "local")
        last: dict[str, Any] = {}
        out: list[Violation] = []
        for snap in trace.snapshots:
            for key, row in sorted(_rows(snap, src, b["table"]).items()):
                cur = row.get(b["field"])
                if key not in last:
                    if "initial" in b and cur not in b["initial"]:
                        out.append(
                            Violation(
                                inv.id,
                                inv.severity,
                                inv.kind,
                                f"{b['table']}[{key}] starts in {cur!r}",
                                {
                                    "key": key,
                                    "observed": cur,
                                    "expected": b["initial"],
                                    "snapshot_seq": snap.seq,
                                },
                                [],
                                snap.t,
                            )
                        )
                    last[key] = cur
                    continue
                prev = last[key]
                if cur != prev and cur not in b["allowed"].get(str(prev), []):
                    env = {"row": row, "config": trace.config}
                    out.append(
                        Violation(
                            inv.id,
                            inv.severity,
                            inv.kind,
                            f"{b['table']}[{key}].{b['field']}: {prev!r} -> {cur!r} not allowed",
                            {
                                "key": key,
                                "from": prev,
                                "to": cur,
                                "row": row,
                                "expected": b["allowed"].get(str(prev), []),
                                "observed": cur,
                                "snapshot_seq": snap.seq,
                            },
                            self._impact_expr(inv, env),
                            snap.t,
                        )
                    )
                last[key] = cur
        return out

    def _k_immutable_when(self, inv: Invariant, trace: Trace) -> list[Violation]:
        b = inv.body
        src = b.get("source", "local")
        frozen: dict[str, dict[str, Any]] = {}
        out: list[Violation] = []
        reported: set[str] = set()
        for snap in trace.snapshots:
            rows = _rows(snap, src, b["table"])
            for key, before in frozen.items():
                if key in reported:
                    continue
                row = rows.get(key)
                after = None if row is None else {f: row.get(f) for f in b["fields"]}
                if after != before:
                    reported.add(key)
                    env = {
                        "row": row or {},
                        "config": trace.config,
                        "observed": after,
                        "expected": before,
                    }
                    out.append(
                        Violation(
                            inv.id,
                            inv.severity,
                            inv.kind,
                            f"{b['table']}[{key}] changed after becoming immutable",
                            {
                                "key": key,
                                "expected": before,
                                "observed": after,
                                "snapshot_seq": snap.seq,
                            },
                            self._impact_expr(inv, env),
                            snap.t,
                        )
                    )
            for key, row in rows.items():
                if key not in frozen and evaluate(b["when"], {"row": row, "config": trace.config}):
                    frozen[key] = {f: row.get(f) for f in b["fields"]}
        return out

    def _cross_at(self, inv: Invariant, trace: Trace, snap: Snapshot) -> list[Violation]:
        b = inv.body
        lt = _rows(snap, b["left"]["source"], b["left"]["table"])
        rt = _rows(snap, b["right"]["source"], b["right"]["table"])
        lf, rf = b["left"].get("field"), b["right"].get("field")
        index: dict[Any, list[dict[str, Any]]] = defaultdict(list)
        for rk, rrow in rt.items():
            index[rrow.get(rf) if rf else rk].append(rrow)
        out = []
        for lk, lrow in sorted(lt.items()):
            env: dict[str, Any] = {"left": lrow, "config": trace.config}
            if "where" in b and not evaluate(b["where"], env):
                continue
            matches = index.get(lrow.get(lf) if lf else lk, [])
            if not matches:
                if b.get("missing", "violation") == "violation":
                    out.append(
                        Violation(
                            inv.id,
                            inv.severity,
                            inv.kind,
                            f"{b['left']['table']}[{lk}] has no counterpart in "
                            f"{b['right']['source']}.{b['right']['table']}",
                            {"left_key": lk, "left": lrow, "right": None, "snapshot_seq": snap.seq},
                            self._impact_expr(inv, {**env, "right": {}}),
                            snap.t,
                        )
                    )
                continue
            for rrow in matches:
                e2 = {**env, "right": rrow}
                if not evaluate(b["assert"], e2):
                    out.append(
                        Violation(
                            inv.id,
                            inv.severity,
                            inv.kind,
                            f"{b['left']['source']}.{b['left']['table']}[{lk}] disagrees with "
                            f"{b['right']['source']}.{b['right']['table']}",
                            {"left_key": lk, "left": lrow, "right": rrow, "snapshot_seq": snap.seq},
                            self._impact_expr(inv, e2),
                            snap.t,
                        )
                    )
        return out

    def _k_cross(self, inv: Invariant, trace: Trace) -> list[Violation]:
        if inv.body.get("at", "final") == "every_snapshot":
            out: list[Violation] = []
            seen: set[Any] = set()
            for snap in trace.snapshots:
                for v in self._cross_at(inv, trace, snap):
                    if v.witness["left_key"] not in seen:
                        seen.add(v.witness["left_key"])
                        out.append(v)
            return out
        return self._cross_at(inv, trace, trace.final) if trace.snapshots else []

    def _divergence(self, inv: Invariant, trace: Trace) -> int:
        """Simulated seconds during which the cross-system assertion was false."""
        total = 0
        snaps = trace.snapshots
        for a, b in itertools.pairwise(snaps):
            if self._cross_at(inv, trace, a):
                total += max(0, b.t - a.t)
        return total

    def _k_reference(self, inv: Invariant, trace: Trace) -> list[Violation]:
        b = inv.body
        model = MODELS[b["model"]]
        src = b.get("source", "local")
        out = []
        for key, row in sorted(_rows(trace.final, src, b["table"]).items()):
            env = {"row": row, "config": trace.config}
            if "where" in b and not evaluate(b["where"], env):
                continue
            expected = model(row, trace, b.get("params", {}))
            if expected is None:
                continue
            observed = row.get(b["field"])
            if observed == expected:
                continue
            impacts: list[Impact] = []
            imp = inv.impact
            if imp["type"] == "reference_difference":
                try:
                    diff = _as_int(observed) - _as_int(expected)
                except (ExprError, TypeError):
                    diff = 0
                if diff:
                    cat = imp["positive"] if diff > 0 else imp["negative"]
                    cur = row.get(imp.get("currency_field", "currency"), "XXX")
                    impacts = [Impact(str(cur), abs(diff), cat)]
            elif imp["type"] == "expression":
                impacts = self._impact_expr(
                    inv, {**env, "observed": observed, "expected": expected}
                )
            out.append(
                Violation(
                    inv.id,
                    inv.severity,
                    inv.kind,
                    f"{b['table']}[{key}].{b['field']} = {observed!r}, reference model "
                    f"{b['model']} expects {expected!r}",
                    {
                        "table": b["table"],
                        "key": key,
                        "row": row,
                        "expected": expected,
                        "observed": observed,
                    },
                    impacts,
                    trace.final.t,
                )
            )
        return out

    def _k_metamorphic(self, inv: Invariant, trace: Trace) -> list[Violation]:
        assert self.rerun is not None
        b = inv.body
        other = self.rerun(b["relation"])
        out = []
        for cmp in b["compare"]:
            src = cmp.get("source", "local")
            a = _rows(trace.final, src, cmp["table"])
            c = _rows(other.final, src, cmp["table"])
            proj_a = {k: {f: r.get(f) for f in cmp["fields"]} for k, r in a.items()}
            proj_c = {k: {f: r.get(f) for f in cmp["fields"]} for k, r in c.items()}
            if proj_a != proj_c:
                diff_keys = sorted(set(proj_a) ^ set(proj_c)) + sorted(
                    k for k in set(proj_a) & set(proj_c) if proj_a[k] != proj_c[k]
                )
                out.append(
                    Violation(
                        inv.id,
                        inv.severity,
                        inv.kind,
                        f"{cmp['table']} differs under relation {b['relation']}",
                        {
                            "relation": b["relation"],
                            "table": cmp["table"],
                            "keys": diff_keys[:10],
                            "expected": {k: proj_a.get(k) for k in diff_keys[:5]},
                            "observed": {k: proj_c.get(k) for k in diff_keys[:5]},
                        },
                        [],
                        other.final.t,
                    )
                )
        return out
