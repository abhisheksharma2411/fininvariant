"""Demo checkout service against the Stripe-like emulator.

Starting point of the FinInvariant demonstration (examples/demo-checkout/README.md).
"""

import hashlib
import hmac
import json
from decimal import ROUND_HALF_UP, Decimal

from fininvariant_runtime import ProviderError, ProviderTimeout

EXPONENT = {"USD": 2, "EUR": 2, "JPY": 0, "KWD": 3}
TOLERANCE_S = 300


def to_minor(price: str, currency: str) -> int:
    scaled = Decimal(price).scaleb(EXPONENT[currency])
    return int(scaled.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def handle(msg, ctx):
    if msg["kind"] == "api" and msg["op"] == "checkout":
        return checkout(msg["args"], ctx)
    if msg["kind"] == "webhook":
        return webhook(msg, ctx)
    return {"status": 200}


def checkout(a, ctx):
    tenant, oid = a["tenant"], a["order_id"]
    ref = f"{tenant}/{oid}"
    order = ctx.db.get("orders", ref)
    if order and order["status"] == "paid":
        return {"status": 200, "body": order}
    amount = to_minor(a["price"], a["currency"]) * int(a.get("quantity", 1))
    if order is None:
        order = {"id": oid, "tenant": tenant, "order_ref": ref, "amount": amount,
                 "currency": a["currency"], "status": "pending", "charge_id": None,
                 "refunded_amount": 0, "disputed": False}
        ctx.db.put("orders", ref, order)
    try:
        pi = ctx.provider.call("payment_intents.create", {
            "account": tenant,
            "amount": amount,
            "currency": a["currency"].lower(),
            "metadata": {"order_id": oid},
            "payment_method": "pm_card_chargeDeclined" if a.get("card") == "declined" else "pm_card_visa",
            "idempotency_key": f"checkout-{ref}-{ctx.now}",
        })
    except ProviderTimeout:
        return {"status": 503}
    except ProviderError:
        order["status"] = "failed"
        ctx.db.put("orders", ref, order)
        return {"status": 402}
    if pi["status"] == "succeeded" and order["status"] in ("pending", "failed"):
        order["status"] = "paid"
        order["charge_id"] = pi["id"]
    ctx.db.put("orders", ref, order)
    return {"status": 200, "body": order}


def verify(headers, body, secret, now):
    parts = dict(p.split("=", 1) for p in headers.get("Stripe-Signature", "").split(",") if "=" in p)
    if "t" not in parts or "v1" not in parts:
        return False
    if abs(now - int(parts["t"])) > TOLERANCE_S:
        return False
    expected = hmac.new(secret.encode(), f"{parts['t']}.{body}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"])


def webhook(msg, ctx):
    if not verify(msg["headers"], msg["body"], ctx.config["webhook_secret"], ctx.now):
        return {"status": 400}
    event = json.loads(msg["body"])
    if ctx.db.get("processed_events", event["id"]):
        return {"status": 200}
    obj = event["data"]["object"]
    if event["type"] == "payment_intent.succeeded":
        ref = f"{event['account']}/{obj['metadata']['order_id']}"
        order = ctx.db.get("orders", ref)
        if order is not None and order["status"] in ("pending", "failed"):
            order["status"] = "paid"
            order["charge_id"] = obj["id"]
            ctx.db.put("orders", ref, order)
    ctx.db.put("processed_events", event["id"], {"type": event["type"]})
    return {"status": 200}
