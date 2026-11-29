"""Conventional unit tests for the demo checkout service.

They are the kind of tests a developer typically writes: happy paths, a
declined card, signature checking, and a duplicate webhook. They pass on the
starting code, which still contains a duplicate-charge defect.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import service  # noqa: E402
from fakes import FakeCtx, FakeProvider, signed_webhook  # noqa: E402
from fininvariant_runtime import ProviderError  # noqa: E402

ORDER = {"tenant": "acct_a", "order_id": "o1", "price": "19.99", "currency": "USD", "quantity": 2}
PI = {"id": "pi_1", "status": "succeeded", "amount": 3998}


def test_checkout_charges_amount_in_minor_units():
    ctx = FakeCtx(FakeProvider([PI]))
    r = service.handle({"kind": "api", "op": "checkout", "args": ORDER}, ctx)
    assert r["status"] == 200
    method, args = ctx.provider.calls[0]
    assert method == "payment_intents.create"
    assert args["amount"] == 3998
    assert ctx.db.get("orders", "acct_a/o1")["status"] == "paid"


def test_zero_decimal_currency():
    ctx = FakeCtx(FakeProvider([{**PI, "amount": 500}]))
    service.handle({"kind": "api", "op": "checkout",
                    "args": {**ORDER, "price": "500", "currency": "JPY", "quantity": 1}}, ctx)
    assert ctx.provider.calls[0][1]["amount"] == 500


def test_declined_card_marks_order_failed():
    ctx = FakeCtx(FakeProvider([ProviderError("card_declined", "declined", 402)]))
    r = service.handle({"kind": "api", "op": "checkout", "args": ORDER}, ctx)
    assert r["status"] == 402
    assert ctx.db.get("orders", "acct_a/o1")["status"] == "failed"


def test_paid_order_is_not_charged_again():
    ctx = FakeCtx(FakeProvider([PI]))
    service.handle({"kind": "api", "op": "checkout", "args": ORDER}, ctx)
    service.handle({"kind": "api", "op": "checkout", "args": ORDER}, ctx)
    assert len(ctx.provider.calls) == 1


def _event(eid="evt_1"):
    return {"id": eid, "type": "payment_intent.succeeded", "account": "acct_a",
            "data": {"object": {"id": "pi_1", "status": "succeeded", "metadata": {"order_id": "o1"}}}}


def test_webhook_marks_pending_order_paid():
    ctx = FakeCtx()
    ctx.db.put("orders", "acct_a/o1", {"id": "o1", "tenant": "acct_a", "status": "pending",
                                       "charge_id": None, "amount": 3998, "currency": "USD"})
    assert service.handle(signed_webhook(_event()), ctx)["status"] == 200
    assert ctx.db.get("orders", "acct_a/o1")["status"] == "paid"


def test_webhook_with_bad_signature_is_rejected():
    ctx = FakeCtx()
    msg = signed_webhook(_event(), secret="whsec_wrong")
    assert service.handle(msg, ctx)["status"] == 400


def test_duplicate_webhook_is_processed_once():
    ctx = FakeCtx()
    ctx.db.put("orders", "acct_a/o1", {"id": "o1", "tenant": "acct_a", "status": "pending",
                                       "charge_id": None, "amount": 3998, "currency": "USD"})
    service.handle(signed_webhook(_event()), ctx)
    service.handle(signed_webhook(_event()), ctx)
    assert ctx.db.get("processed_events", "evt_1") is not None
