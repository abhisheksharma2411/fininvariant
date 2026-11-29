"""Unit tests for the order payment service."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import service  # noqa: E402
from fakes import FakeCtx, FakeProvider, signed_webhook  # noqa: E402
from fininvariant_runtime import ProviderError  # noqa: E402

ORDER = {"tenant": "acct_a", "order_id": "o1", "price": "19.99", "currency": "USD", "quantity": 2}


def ctx_for(provider, responses=()):
    c = FakeCtx(FakeProvider(list(responses)))
    c.config.update({"provider": provider, "paypal_webhook_id": "WH-1"})
    return c


def checkout(c, **over):
    return service.handle({"kind": "api", "op": "checkout", "args": {**ORDER, **over}}, c)


def test_stripe_checkout_marks_paid():
    c = ctx_for("stripe_like", [{"id": "pi_1", "status": "succeeded"}])
    assert checkout(c)["status"] == 200
    assert c.provider.calls[0][1]["amount"] == 3998
    assert c.db.get("orders", "acct_a/o1")["status"] == "paid"


def test_stripe_declined_card():
    c = ctx_for("stripe_like", [ProviderError("card_declined", "no", 402)])
    assert checkout(c)["status"] == 402
    assert c.db.get("orders", "acct_a/o1")["status"] == "failed"


def test_paid_order_not_charged_twice():
    c = ctx_for("stripe_like", [{"id": "pi_1", "status": "succeeded"}])
    checkout(c)
    checkout(c)
    assert len(c.provider.calls) == 1


def test_paddle_checkout_sends_lowest_denomination_string():
    c = ctx_for("paddle_like", [{"data": []}, {"id": "txn_1", "status": "completed"}])
    checkout(c)
    item = c.provider.calls[1][1]["items"][0]
    assert item["unit_price"]["amount"] == "3998"
    assert c.db.get("orders", "acct_a/o1")["charge_id"] == "txn_1"


def test_paypal_checkout_sends_decimal_value():
    cap = {"id": "CAP1", "status": "COMPLETED"}
    c = ctx_for("paypal_like", [{"id": "ORD1", "status": "CREATED"},
                                {"status": "COMPLETED", "purchase_units": [{"payments": {"captures": [cap]}}]}])
    checkout(c)
    assert c.provider.calls[0][1]["purchase_units"][0]["amount"]["value"] == "39.98"
    assert c.db.get("orders", "acct_a/o1")["status"] == "paid"


def test_partial_refund_then_over_refund_rejected():
    c = ctx_for("stripe_like", [{"id": "pi_1", "status": "succeeded"},
                                {"id": "re_1"}, {"amount_refunded": 1999}])
    checkout(c)
    r = service.handle({"kind": "api", "op": "refund",
                        "args": {"tenant": "acct_a", "order_id": "o1", "fraction": "0.5", "refund_id": "r1"}}, c)
    assert r["status"] == 200
    assert c.db.get("orders", "acct_a/o1")["status"] == "partially_refunded"
    r = service.handle({"kind": "api", "op": "refund",
                        "args": {"tenant": "acct_a", "order_id": "o1", "fraction": "1", "refund_id": "r2"}}, c)
    assert r["status"] == 400


def _pi_event(eid="evt_1", oid="o1"):
    return {"id": eid, "type": "payment_intent.succeeded", "account": "acct_a",
            "data": {"object": {"id": "pi_9", "metadata": {"order_id": oid}}}}


def test_webhook_marks_pending_order_paid_once():
    c = ctx_for("stripe_like")
    c.db.put("orders", "acct_a/o1", {"id": "o1", "tenant": "acct_a", "order_ref": "acct_a/o1", "amount": 100,
                                     "currency": "USD", "status": "pending", "charge_id": None,
                                     "refunded_amount": 0, "refunds": {}, "pending_refund": 0,
                                     "disputed": False})
    assert service.handle(signed_webhook(_pi_event()), c)["status"] == 200
    service.handle(signed_webhook(_pi_event()), c)
    o = c.db.get("orders", "acct_a/o1")
    assert o["status"] == "paid" and o["charge_id"] == "pi_9"


def test_webhook_bad_signature_rejected():
    c = ctx_for("stripe_like")
    assert service.handle(signed_webhook(_pi_event(), secret="whsec_other"), c)["status"] == 400


def test_unknown_event_type_is_acknowledged():
    c = ctx_for("stripe_like")
    ev = {"id": "evt_2", "type": "customer.created", "account": "acct_a", "data": {"object": {}}}
    assert service.handle(signed_webhook(ev), c)["status"] == 200
    assert json.loads(json.dumps(c.db.get("processed_events", "evt_2")))
