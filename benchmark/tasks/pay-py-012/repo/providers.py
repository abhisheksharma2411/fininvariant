"""Provider adapters. Each turns provider-native requests, responses and
webhooks into the small vocabulary the order logic uses."""

import hashlib
import hmac
import json
from decimal import Decimal

from fininvariant_runtime import ProviderError, ProviderTimeout  # noqa: F401
from money import from_minor


def _parse_header(value, sep):
    return dict(p.split("=", 1) for p in value.split(sep) if "=" in p)


class StripeAdapter:
    tolerance = 300

    def charge(self, ctx, order, args):
        pi = ctx.provider.call("payment_intents.create", {
            "account": order["tenant"],
            "amount": order["amount"],
            "currency": order["currency"].lower(),
            "metadata": {"order_id": order["id"]},
            "payment_method": "pm_card_chargeDeclined" if args.get("card") == "declined" else "pm_card_visa",
            "idempotency_key": f"checkout:{order['order_ref']}",
        })
        return pi["id"], pi["status"] == "succeeded"

    def refund(self, ctx, order, amount, refund_id):
        ctx.provider.call("refunds.create", {
            "account": order["tenant"], "payment_intent": order["charge_id"], "amount": amount,
            "idempotency_key": f"refund:{order['order_ref']}:{refund_id}",
        })
        pi = ctx.provider.call("payment_intents.retrieve", {"account": order["tenant"], "id": order["charge_id"]})
        return {"total": pi["amount_refunded"]}

    def verify(self, ctx, headers, body):
        parts = _parse_header(headers.get("Stripe-Signature", ""), ",")
        if "t" not in parts or "v1" not in parts:
            return False
        if abs(ctx.now - int(parts["t"])) > self.tolerance:
            return False
        secret = ctx.config["webhook_secret"].encode()
        expected = hmac.new(secret, f"{parts['t']}.{body}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, parts["v1"])

    def parse(self, body):
        ev = json.loads(body)
        obj = ev["data"]["object"]
        base = {"event_id": ev["id"], "tenant": ev["account"]}
        if ev["type"] == "payment_intent.succeeded":
            return {**base, "kind": "charge", "order_id": obj["metadata"]["order_id"], "charge_id": obj["id"]}
        if ev["type"] == "charge.refunded":
            return {**base, "kind": "refund_total", "order_id": obj["metadata"]["order_id"],
                    "charge_id": obj["payment_intent"], "total": obj["amount_refunded"]}
        if ev["type"] == "charge.dispute.created":
            return {**base, "kind": "dispute", "charge_id": obj["payment_intent"]}
        return {**base, "kind": "ignored"}

    def list_all(self, ctx, tenant):
        res = ctx.provider.call("payment_intents.list", {"account": tenant})
        return [{"order_id": p["metadata"]["order_id"], "charge_id": p["id"],
                 "captured": p["amount_received"] > 0, "amount": p["amount"],
                 "currency": p["currency"].upper(), "refunded_total": p["amount_refunded"],
                 "disputed": p.get("disputed", False)}
                for p in res["data"]]


class PaddleAdapter:
    tolerance = 5

    def charge(self, ctx, order, args):
        # Paddle has no client idempotency keys: look before creating.
        found = ctx.provider.call("transactions.list", {"account": order["tenant"], "order_id": order["id"]})
        for t in found["data"]:
            if t["status"] == "completed":
                return t["id"], True
        txn = ctx.provider.call("transactions.create", {
            "account": order["tenant"], "currency_code": order["currency"],
            "items": [{"unit_price": {"amount": str(int(Decimal(args["price"]) * 100)),
                                      "currency_code": order["currency"]},
                       "quantity": int(args.get("quantity", 1))}],
            "custom_data": {"order_id": order["id"]},
            "payment_method": "declined" if args.get("card") == "declined" else "card",
        })
        return txn["id"], txn["status"] == "completed"

    def refund(self, ctx, order, amount, refund_id):
        ctx.provider.call("adjustments.create", {
            "account": order["tenant"], "transaction_id": order["charge_id"], "action": "refund",
            "type": "partial", "amount": amount, "reason": refund_id,
        })
        return {"pending": amount}

    def verify(self, ctx, headers, body):
        parts = _parse_header(headers.get("Paddle-Signature", ""), ";")
        if "ts" not in parts or "h1" not in parts:
            return False
        if abs(ctx.now - int(parts["ts"])) > self.tolerance:
            return False
        secret = ctx.config["webhook_secret"].encode()
        expected = hmac.new(secret, f"{parts['ts']}:{body}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, parts["h1"])

    def parse(self, body):
        ev = json.loads(body)
        d = ev["data"]
        base = {"event_id": ev["event_id"], "tenant": ev["account"]}
        if ev["event_type"] == "transaction.completed":
            return {**base, "kind": "charge", "order_id": d["custom_data"]["order_id"], "charge_id": d["id"]}
        if ev["event_type"] == "adjustment.updated" and d["status"] == "approved" and d["action"] == "refund":
            return {**base, "kind": "refund", "order_id": d["custom_data"]["order_id"],
                    "charge_id": d["transaction_id"], "refund_id": d["id"], "amount": int(d["totals"]["total"])}
        return {**base, "kind": "ignored"}

    def list_all(self, ctx, tenant):
        res = ctx.provider.call("transactions.list", {"account": tenant})
        return [{"order_id": t["custom_data"]["order_id"], "charge_id": t["id"],
                 "captured": t["status"] == "completed",
                 "amount": int(t["details"]["totals"]["grand_total"]), "currency": t["currency_code"],
                 "refunded_total": int(t["details"]["totals"]["refunded"]), "disputed": False}
                for t in res["data"]]


class PayPalAdapter:
    def charge(self, ctx, order, args):
        ref = order["order_ref"]
        o = ctx.provider.call("orders.create", {
            "account": order["tenant"], "intent": "CAPTURE", "request_id": f"order:{ref}",
            "purchase_units": [{"custom_id": order["id"], "amount": {
                "currency_code": order["currency"], "value": from_minor(order["amount"], order["currency"])}}],
        })
        try:
            res = ctx.provider.call("orders.capture", {
                "account": order["tenant"], "id": o["id"], "request_id": f"capture:{ref}",
                "payment_source": "declined" if args.get("card") == "declined" else "card",
            })
        except ProviderError as e:
            if e.type != "ORDER_ALREADY_CAPTURED":
                raise
            caps = ctx.provider.call("captures.list", {"account": order["tenant"], "custom_id": order["id"]})
            cap = caps["items"][0]
            return cap["id"], True
        cap = res["purchase_units"][0]["payments"]["captures"][0]
        return cap["id"], cap["status"] == "COMPLETED"

    def refund(self, ctx, order, amount, refund_id):
        r = ctx.provider.call("captures.refund", {
            "account": order["tenant"], "capture_id": order["charge_id"],
            "amount": {"value": from_minor(amount, order["currency"]), "currency_code": order["currency"]},
            "request_id": f"refund:{order['order_ref']}:{refund_id}",
        })
        return {"refund_id": r["id"], "amount": amount}

    def verify(self, ctx, headers, body):
        if "PAYPAL-TRANSMISSION-SIG" not in headers:
            return False
        res = ctx.provider.call("notifications.verify_webhook_signature", {
            "transmission_id": headers.get("PAYPAL-TRANSMISSION-ID"),
            "transmission_time": headers.get("PAYPAL-TRANSMISSION-TIME"),
            "transmission_sig": headers.get("PAYPAL-TRANSMISSION-SIG"),
            "webhook_id": ctx.config["paypal_webhook_id"], "webhook_event": body,
        })
        return res["verification_status"] == "SUCCESS"

    def parse(self, body):
        ev = json.loads(body)
        r = ev["resource"]
        base = {"event_id": ev["id"], "tenant": ev["account"]}
        if ev["event_type"] == "PAYMENT.CAPTURE.COMPLETED":
            return {**base, "kind": "charge", "order_id": r["custom_id"], "charge_id": r["id"]}
        if ev["event_type"] == "PAYMENT.CAPTURE.REFUNDED":
            up = next(link["href"] for link in r["links"] if link["rel"] == "up")
            cur = r["amount"]["currency_code"]
            from money import to_minor
            return {**base, "kind": "refund", "order_id": r["custom_id"], "charge_id": up.rsplit("/", 1)[1],
                    "refund_id": r["id"], "amount": to_minor(r["amount"]["value"], cur)}
        return {**base, "kind": "ignored"}

    def list_all(self, ctx, tenant):
        from money import to_minor
        res = ctx.provider.call("captures.list", {"account": tenant})
        out = []
        for c in res["items"]:
            cur = c["amount"]["currency_code"]
            tr = c.get("total_refunded_amount")
            out.append({"order_id": c["custom_id"], "charge_id": c["id"], "captured": True,
                        "amount": to_minor(c["amount"]["value"], cur), "currency": cur,
                        "refunded_total": to_minor(tr["value"], tr["currency_code"]) if tr else 0,
                        "disputed": False})
        return out


ADAPTERS = {"stripe_like": StripeAdapter, "paddle_like": PaddleAdapter, "paypal_like": PayPalAdapter}
