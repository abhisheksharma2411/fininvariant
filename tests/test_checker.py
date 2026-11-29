from fininvariant.spec.loader import parse
from fininvariant.trace import Trace
from fininvariant.verification.checker import Checker


def inv(prop, impact=None, **kw):
    d = {
        "schema_version": "fininvariant/v1",
        "id": kw.get("id", "inv_x"),
        "title": "t t t",
        "scope": "payment",
        "severity": "high",
        "requires": ["payments"],
        "property": prop,
        "monetary_impact": impact or {"type": "none"},
    }
    if "for_each" in kw:
        d["quantification"] = {"for_each": kw["for_each"]}
    return parse(d)


def test_count_and_duplicate_impact():
    tr = Trace()
    for amt in (500, 500):
        tr.add(1, "provider", "charge.succeeded", order_ref="a/o1", amount=amt, currency="USD")
    tr.add(1, "provider", "charge.succeeded", order_ref="a/o2", amount=900, currency="USD")
    i = inv(
        {"count": {"event": "charge.succeeded", "where": {"order_ref": "$current"}, "lte": 1}},
        {"type": "duplicate_amount", "amount_field": "amount", "category": "duplicate_charge"},
        for_each="order_ref",
    )
    r = Checker([i]).check(tr)
    assert len(r.violations) == 1
    assert r.violations[0].impacts[0].amount == 500


def test_sum_compare():
    tr = Trace()
    tr.add(1, "provider", "capture.succeeded", charge_id="c1", amount=100, currency="USD")
    tr.add(2, "provider", "refund.succeeded", charge_id="c1", amount=150, currency="USD")
    i = inv(
        {
            "sum_compare": {
                "left": {
                    "sum": "amount",
                    "event": "refund.succeeded",
                    "where": {"charge_id": "$current"},
                },
                "op": "lte",
                "right": {
                    "sum": "amount",
                    "event": "capture.succeeded",
                    "where": {"charge_id": "$current"},
                },
            }
        },
        {"type": "excess_amount", "category": "revenue_leakage"},
        for_each="charge_id",
    )
    v = Checker([i]).check(tr).violations
    assert v and v[0].impacts[0].amount == 50


def snap(tr, t, local, provider=None):
    tr.snapshot(t, local, provider or {})


def test_transitions_and_immutable():
    tr = Trace()
    snap(tr, 0, {"orders": {"o": {"status": "paid", "total": 5}}})
    snap(tr, 1, {"orders": {"o": {"status": "refunded", "total": 5}}})
    snap(tr, 2, {"orders": {"o": {"status": "paid", "total": 6}}})
    t = inv(
        {
            "transitions": {
                "table": "orders",
                "field": "status",
                "allowed": {"paid": ["refunded"], "refunded": []},
            }
        }
    )
    m = inv(
        {
            "immutable_when": {
                "table": "orders",
                "when": {"eq": ["$row.status", "paid"]},
                "fields": ["total"],
            }
        },
        id="inv_y",
    )
    r = Checker([t, m]).check(tr)
    assert {v.invariant_id for v in r.violations} == {"inv_x", "inv_y"}


def test_cross_missing_and_divergence_time():
    tr = Trace()
    snap(tr, 0, {"orders": {"o": {"charge_id": "c1", "status": "paid"}}}, {"charges": {}})
    snap(
        tr,
        50,
        {"orders": {"o": {"charge_id": "c1", "status": "paid"}}},
        {"charges": {"c1": {"captured": 1}}},
    )
    snap(
        tr,
        60,
        {"orders": {"o": {"charge_id": "c1", "status": "paid"}}},
        {"charges": {"c1": {"captured": 1}}},
    )
    c = inv(
        {
            "cross": {
                "left": {"source": "local", "table": "orders", "field": "charge_id"},
                "right": {"source": "provider", "table": "charges"},
                "assert": {"gt": ["$right.captured", 0]},
            }
        }
    )
    r = Checker([c]).check(tr)
    assert r.passed and r.divergence_seconds["inv_x"] == 50


def test_group_balance():
    tr = Trace()
    snap(
        tr,
        0,
        {
            "ledger": {
                "1": {"txn": "t1", "amount": 10, "currency": "USD"},
                "2": {"txn": "t1", "amount": -9, "currency": "USD"},
            }
        },
    )
    g = inv(
        {
            "group": {
                "table": "ledger",
                "group_by": "txn",
                "assert": {"eq": [{"sum": "$group[*].amount"}, 0]},
            }
        }
    )
    assert not Checker([g]).check(tr).passed


def test_eval_error_is_recorded_not_passed():
    tr = Trace()
    snap(tr, 0, {"t": {"a": {"x": 0.5}}})
    s = inv({"state": {"table": "t", "assert": {"gt": ["$row.x", 0]}}})
    r = Checker([s]).check(tr)
    assert not r.passed and "inv_x" in r.errors
