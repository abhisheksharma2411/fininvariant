"""Load and validate invariant specifications.

Validation is two-stage: JSON Schema (structure) and semantic checks
(expression syntax, declared variables, impact fields that match the property
kind, reference models that exist).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from fininvariant import SPEC_SCHEMA_VERSION
from fininvariant.spec.expr import check_syntax

SCHEMA_PATH = Path(__file__).parent / "schemas" / "invariant-v1.schema.json"


class SpecError(ValueError):
    pass


@lru_cache(maxsize=1)
def schema() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(SCHEMA_PATH.read_text())
    return data


@dataclass(frozen=True)
class Invariant:
    id: str
    title: str
    scope: str
    severity: str
    requires: tuple[str, ...]
    kind: str
    body: dict[str, Any]
    impact: dict[str, Any]
    for_each: str | None = None
    description: str = ""
    sources: tuple[str, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def applies_to(self, capabilities: set[str]) -> bool:
        return set(self.requires) <= capabilities


_VARS_BY_KIND: dict[str, dict[str, set[str]]] = {
    "state": {"where": {"row", "config"}, "assert": {"row", "config", "provider", "local"}},
    "group": {
        "where": {"row", "config"},
        "assert": {"group", "key", "config", "provider", "local"},
    },
    "immutable_when": {"when": {"row", "config"}},
    "cross": {"where": {"left", "config"}, "assert": {"left", "right", "config"}},
    "reference": {"where": {"row", "config"}},
}

_IMPACT_KINDS: dict[str, set[str]] = {
    "duplicate_amount": {"count"},
    "excess_amount": {"sum_compare"},
    "reference_difference": {"reference"},
    "expression": {
        "state",
        "cross",
        "group",
        "immutable_when",
        "transitions",
        "metamorphic",
        "reference",
    },
    "none": {
        "count",
        "sum_compare",
        "state",
        "group",
        "transitions",
        "immutable_when",
        "cross",
        "reference",
        "metamorphic",
    },
}


def _semantic_errors(doc: dict[str, Any], models: set[str] | None) -> list[str]:
    errs: list[str] = []
    ((kind, body),) = doc["property"].items()
    for key, variables in _VARS_BY_KIND.get(kind, {}).items():
        if key in body:
            errs += [f"property.{kind}.{key}: {e}" for e in check_syntax(body[key], variables)]
    if kind in ("count", "sum_compare"):
        qf = doc.get("quantification", {}).get("for_each")
        blobs = [body.get("where", {})]
        if kind == "sum_compare":
            blobs = [body["left"].get("where", {})]
            if isinstance(body["right"], dict):
                blobs.append(body["right"].get("where", {}))
        uses_current = any("$current" in v for b in blobs for v in b.values() if isinstance(v, str))
        if uses_current and not qf:
            errs.append("$current used without quantification.for_each")
    impact = doc["monetary_impact"]
    itype = impact["type"]
    if kind not in _IMPACT_KINDS[itype]:
        errs.append(f"monetary_impact.type {itype!r} does not apply to property kind {kind!r}")
    if itype == "duplicate_amount" and "amount_field" not in impact:
        errs.append("duplicate_amount needs amount_field")
    if itype == "expression":
        if "amount" not in impact or "currency" not in impact:
            errs.append("expression impact needs amount and currency")
        ivars = {"row", "left", "right", "group", "config", "observed", "expected"}
        for k in ("amount", "currency"):
            if k in impact:
                errs += [f"monetary_impact.{k}: {e}" for e in check_syntax(impact[k], ivars)]
    signed = "positive" in impact and "negative" in impact
    if itype not in ("none", "reference_difference") and "category" not in impact and not signed:
        errs.append("monetary impact needs a category (or positive and negative)")
    if itype == "reference_difference" and not ("positive" in impact and "negative" in impact):
        errs.append("reference_difference needs positive and negative categories")
    if kind == "reference" and models is not None and body["model"] not in models:
        errs.append(f"unknown reference model {body['model']!r}")
    if kind == "transitions":
        states = set(body["allowed"])
        for nxt in body["allowed"].values():
            states |= set(nxt)
        for s in body.get("initial", []):
            if s not in states:
                errs.append(f"initial state {s!r} not in transition table")
    return errs


def normalize(doc: dict[str, Any]) -> dict[str, Any]:
    """Accept the sibling-comparator form used in the project brief::

        property:
          count: {event: charge.succeeded, where: {...}}
          lte: 1

    by moving the comparator inside ``count``. The schema stays strict.
    """
    prop = doc.get("property")
    if isinstance(prop, dict) and "count" in prop and isinstance(prop["count"], dict):
        cmps = [k for k in ("lte", "gte", "eq") if k in prop]
        if cmps:
            prop = dict(prop)
            count = dict(prop["count"])
            for k in cmps:
                count[k] = prop.pop(k)
            prop["count"] = count
            doc = {**doc, "property": prop}
    return doc


def parse(doc: dict[str, Any], models: set[str] | None = None) -> Invariant:
    doc = normalize(doc)
    try:
        jsonschema.validate(doc, schema())
    except jsonschema.ValidationError as exc:
        where = "/".join(str(p) for p in exc.absolute_path) or "<root>"
        raise SpecError(f"{doc.get('id', '?')}: schema error at {where}: {exc.message}") from exc
    errs = _semantic_errors(doc, models)
    if errs:
        raise SpecError(f"{doc['id']}: " + "; ".join(errs))
    ((kind, body),) = doc["property"].items()
    return Invariant(
        id=doc["id"],
        title=doc["title"],
        scope=doc["scope"],
        severity=doc["severity"],
        requires=tuple(doc["requires"]),
        kind=kind,
        body=body,
        impact=doc["monetary_impact"],
        for_each=doc.get("quantification", {}).get("for_each"),
        description=doc.get("description", ""),
        sources=tuple(doc.get("rationale_sources", [])),
        raw=doc,
    )


def load_file(path: Path, models: set[str] | None = None) -> list[Invariant]:
    docs = [d for d in yaml.safe_load_all(path.read_text()) if d is not None]
    out = []
    for d in docs:
        if d.get("schema_version") != SPEC_SCHEMA_VERSION:
            raise SpecError(f"{path}: unsupported schema_version {d.get('schema_version')!r}")
        out.append(parse(d, models))
    return out


def load_dir(path: Path, models: set[str] | None = None) -> dict[str, Invariant]:
    if models is None:
        from fininvariant.reference_model.registry import MODELS

        models = set(MODELS)
    found: dict[str, Invariant] = {}
    for p in sorted(path.glob("*.yaml")):
        for inv in load_file(p, models):
            if inv.id in found:
                raise SpecError(f"duplicate invariant id {inv.id!r} in {p}")
            found[inv.id] = inv
    return found
