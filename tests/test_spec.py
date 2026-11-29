import copy

import pytest

from fininvariant.spec.loader import SpecError, load_dir, parse
from fininvariant.tasks import INVARIANTS

BASE = {
    "schema_version": "fininvariant/v1",
    "id": "no_dup",
    "title": "x x x",
    "scope": "payment",
    "severity": "critical",
    "requires": ["payments"],
    "quantification": {"for_each": "order_ref"},
    "property": {
        "count": {"event": "charge.succeeded", "where": {"order_ref": "$current"}},
        "lte": 1,
    },
    "monetary_impact": {
        "type": "duplicate_amount",
        "amount_field": "amount",
        "category": "duplicate_charge",
    },
}


def test_library_loads():
    invs = load_dir(INVARIANTS)
    assert len(invs) >= 20
    assert all(i.requires for i in invs.values())


def test_brief_sibling_form_accepted():
    inv = parse(copy.deepcopy(BASE))
    assert inv.body["lte"] == 1 and inv.kind == "count"


@pytest.mark.parametrize(
    "mutate,msg",
    [
        (lambda d: d.pop("quantification"), "$current used without"),
        (lambda d: d["monetary_impact"].update(type="excess_amount"), "does not apply"),
        (lambda d: d["monetary_impact"].pop("amount_field"), "needs amount_field"),
        (lambda d: d.update(severity="urgent"), "schema error"),
        (lambda d: d.update(id="Bad-Id"), "schema error"),
        (
            lambda d: d.update(
                property={"state": {"table": "t", "assert": {"eq": ["$nope.a", 1]}}},
                monetary_impact={"type": "none"},
            ),
            "undeclared variable",
        ),
        (
            lambda d: d.update(
                property={"reference": {"table": "t", "field": "f", "model": "zzz"}},
                monetary_impact={"type": "none"},
            ),
            "unknown reference model",
        ),
    ],
)
def test_invalid_specs_rejected(mutate, msg):
    d = copy.deepcopy(BASE)
    mutate(d)
    with pytest.raises(SpecError, match=msg.replace("$", r"\$")):
        parse(d, models={"invoice_total"})
