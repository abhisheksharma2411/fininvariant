import hashlib
import hmac

import pytest

from fininvariant.providers.adapters import PaddleLike, PayPalLike, StripeLike
from fininvariant.providers.base import AmbiguousTimeout, ProviderError
from fininvariant.trace import Trace


def stripe():
    tr = Trace()
    return StripeLike(tr.add), tr


def create(e, key="k1", amount=1000, now=0, fault=None):
    return e.call(
        "payment_intents.create",
        {
            "account": "acct_a",
            "amount": amount,
            "currency": "usd",
            "metadata": {"order_id": "o1"},
            "idempotency_key": key,
        },
        now,
        fault,
    )


def test_idempotent_replay_and_conflict():
    e, tr = stripe()
    a = create(e)
    assert create(e)["id"] == a["id"]
    assert sum(r["type"] == "charge.succeeded" for r in tr.records) == 1
    with pytest.raises(ProviderError, match="different parameters"):
        create(e, amount=2000)


def test_timeout_after_applies_and_replay_returns_it():
    e, _ = stripe()
    with pytest.raises(AmbiguousTimeout):
        create(e, fault="timeout_after")
    assert len(e.store.charges) == 1
    create(e)  # same key: no second charge
    assert len(e.store.charges) == 1


def test_key_retention_expires():
    e, _ = stripe()
    create(e, now=0)
    create(e, now=24 * 3600 + 1)
    assert len(e.store.charges) == 2


def test_refund_limit_enforced():
    e, _ = stripe()
    pi = create(e)
    e.call("refunds.create", {"payment_intent": pi["id"], "amount": 600}, 1)
    with pytest.raises(ProviderError, match="exceeds"):
        e.call("refunds.create", {"payment_intent": pi["id"], "amount": 600}, 2)


def test_stripe_signature_format():
    e, _ = stripe()
    h = e.sign('{"a":1}', 123)["Stripe-Signature"]
    t, v1 = (x.split("=", 1)[1] for x in h.split(","))
    assert t == "123"
    assert v1 == hmac.new(e.secret.encode(), b'123.{"a":1}', hashlib.sha256).hexdigest()


def test_paddle_refund_needs_approval_and_blocks_second_adjustment():
    tr = Trace()
    e = PaddleLike(tr.add)
    t = e.call(
        "transactions.create",
        {
            "account": "a",
            "currency_code": "USD",
            "items": [{"unit_price": {"amount": "1000"}, "quantity": 1}],
            "custom_data": {"order_id": "o1"},
        },
        0,
    )
    e.call(
        "adjustments.create",
        {
            "account": "a",
            "transaction_id": t["id"],
            "action": "refund",
            "type": "partial",
            "amount": 300,
        },
        1,
    )
    assert not any(r["type"] == "refund.succeeded" for r in tr.records)
    with pytest.raises(ProviderError, match="pending"):
        e.call(
            "adjustments.create",
            {
                "account": "a",
                "transaction_id": t["id"],
                "action": "refund",
                "type": "partial",
                "amount": 100,
            },
            2,
        )
    e.run_due(1 + 600)
    assert sum(r["type"] == "refund.succeeded" for r in tr.records) == 1


def test_paypal_order_captures_once_and_verifies_signature():
    tr = Trace()
    e = PayPalLike(tr.add)
    o = e.call(
        "orders.create",
        {
            "account": "a",
            "purchase_units": [
                {"custom_id": "o1", "amount": {"currency_code": "JPY", "value": "500"}}
            ],
        },
        0,
    )
    e.call("orders.capture", {"account": "a", "id": o["id"]}, 1)
    with pytest.raises(ProviderError, match="ALREADY_CAPTURED"):
        e.call("orders.capture", {"account": "a", "id": o["id"]}, 2)
    assert e.store.charges["CAP00001"]["amount"] == 500
    body = '{"x":1}'
    h = e.sign(body, 10)
    args = {
        "transmission_id": h["PAYPAL-TRANSMISSION-ID"],
        "transmission_time": h["PAYPAL-TRANSMISSION-TIME"],
        "transmission_sig": h["PAYPAL-TRANSMISSION-SIG"],
        "webhook_id": e.profile["webhook_id"],
        "webhook_event": body,
    }
    assert (
        e.call("notifications.verify_webhook_signature", args, 10)["verification_status"]
        == "SUCCESS"
    )
    args["webhook_event"] = '{"x":2}'
    assert (
        e.call("notifications.verify_webhook_signature", args, 10)["verification_status"]
        == "FAILURE"
    )
