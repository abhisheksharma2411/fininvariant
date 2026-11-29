"""Multi-tenant order payment service.

Handles checkout and refund requests, provider webhooks, and a reconciliation
job, against whichever provider ``ctx.config["provider"]`` names.
"""

from decimal import Decimal

from fininvariant_runtime import ProviderError, ProviderTimeout
from money import to_minor
from providers import ADAPTERS


def handle(msg, ctx):
    adapter = ADAPTERS[ctx.config["provider"]]()
    if msg["kind"] == "api":
        if msg["op"] == "checkout":
            return checkout(adapter, msg["args"], ctx)
        if msg["op"] == "refund":
            return refund(adapter, msg["args"], ctx)
        return {"status": 404}
    if msg["kind"] == "webhook":
        return webhook(adapter, msg, ctx)
    if msg["kind"] == "tick" and msg.get("job") == "reconcile":
        return reconcile(adapter, ctx)
    return {"status": 200}


# -- orders -------------------------------------------------------------------


def order_key(tenant, order_id):
    return f"{tenant}/{order_id}"


def recompute_status(order):
    if order["charge_id"] is None:
        return
    if order["refunded_amount"] >= order["amount"]:
        order["status"] = "refunded"
    elif order["refunded_amount"] > 0:
        order["status"] = "partially_refunded"
    else:
        order["status"] = "paid"


def mark_paid(order, charge_id):
    if order["status"] in ("pending", "failed"):
        order["charge_id"] = charge_id
        recompute_status(order)


def apply_refund_total(order, total):
    if total > order["refunded_amount"]:
        order["refunded_amount"] = total
    recompute_status(order)


def apply_refund(order, refund_id, amount):
    if refund_id in order["refunds"]:
        return
    order["refunds"][refund_id] = amount
    order["refunded_amount"] = max(order["refunded_amount"], sum(order["refunds"].values()))
    recompute_status(order)


# -- API ---------------------------------------------------------------------


def checkout(adapter, a, ctx):
    key = order_key(a["tenant"], a["order_id"])
    order = ctx.db.get("orders", key)
    if order is not None and order["status"] not in ("pending", "failed"):
        return {"status": 200, "body": order}
    if order is None:
        amount = to_minor(a["price"], a["currency"]) * int(a.get("quantity", 1))
        order = {"id": a["order_id"], "tenant": a["tenant"], "order_ref": key, "amount": amount,
                 "currency": a["currency"], "status": "pending", "charge_id": None,
                 "refunded_amount": 0, "refunds": {}, "pending_refund": 0, "disputed": False}
        ctx.db.put("orders", key, order)
    try:
        charge_id, captured = adapter.charge(ctx, order, a)
    except ProviderTimeout:
        return {"status": 503}
    except ProviderError as e:
        if e.status >= 500:
            return {"status": 503}
        order["status"] = "failed"
        ctx.db.put("orders", key, order)
        return {"status": 402}
    if captured:
        mark_paid(order, charge_id)
    ctx.db.put("orders", key, order)
    return {"status": 200, "body": order}


def refund(adapter, a, ctx):
    key = order_key(a["tenant"], a["order_id"])
    order = ctx.db.get("orders", key)
    if order is None or order["charge_id"] is None:
        return {"status": 404}
    amount = int(Decimal(order["amount"]) * Decimal(a["fraction"]))
    remaining = order["amount"] - order["refunded_amount"] - order["pending_refund"]
    if amount <= 0 or amount > remaining:
        return {"status": 400, "body": {"error": "refund exceeds remaining amount"}}
    try:
        result = adapter.refund(ctx, order, amount, a["refund_id"])
    except ProviderTimeout:
        apply_refund_total(order, order["refunded_amount"] + amount)
        ctx.db.put("orders", key, order)
        return {"status": 200, "body": order}
    except ProviderError as e:
        return {"status": 503 if e.status >= 500 else 409}
    if "total" in result:
        apply_refund_total(order, result["total"])
    elif "refund_id" in result:
        apply_refund(order, result["refund_id"], result["amount"])
    else:
        order["pending_refund"] += result["pending"]
    ctx.db.put("orders", key, order)
    return {"status": 200, "body": order}


# -- webhooks ----------------------------------------------------------------


def webhook(adapter, msg, ctx):
    if not adapter.verify(ctx, msg["headers"], msg["body"]):
        return {"status": 400}
    ev = adapter.parse(msg["body"])
    if ctx.db.get("processed_events", ev["event_id"]):
        return {"status": 200}
    order = find_order(ctx, ev)
    if order is not None:
        if ev["kind"] == "charge":
            mark_paid(order, ev["charge_id"])
        elif ev["kind"] == "refund_total":
            apply_refund_total(order, ev["total"])
        elif ev["kind"] == "refund":
            order["pending_refund"] = max(0, order["pending_refund"] - ev["amount"])
            apply_refund(order, ev["refund_id"], ev["amount"])
        elif ev["kind"] == "dispute":
            order["disputed"] = True
        ctx.db.put("orders", order["order_ref"], order)
    ctx.db.put("processed_events", ev["event_id"], {"kind": ev["kind"]})
    return {"status": 200}


def find_order(ctx, ev):
    if "order_id" in ev:
        return ctx.db.get("orders", order_key(ev["tenant"], ev["order_id"]))
    for _, order in ctx.db.scan("orders"):
        if order["tenant"] == ev["tenant"] and order["charge_id"] == ev.get("charge_id"):
            return order
    return None


# -- reconciliation ----------------------------------------------------------


def reconcile(adapter, ctx):
    """Bring local orders in line with the provider, including charges whose
    order row was lost (crash before commit, client gave up)."""
    for tenant in ctx.config["tenants"]:
        try:
            charges = adapter.list_all(ctx, tenant)
        except (ProviderTimeout, ProviderError):
            continue
        for ch in charges:
            if not ch["captured"]:
                continue
            key = order_key(tenant, ch["order_id"])
            order = ctx.db.get("orders", key)
            if order is None:
                order = {"id": ch["order_id"], "tenant": tenant, "order_ref": key,
                         "amount": ch["amount"], "currency": ch["currency"], "status": "pending",
                         "charge_id": None, "refunded_amount": 0, "refunds": {},
                         "pending_refund": 0, "disputed": False}
            if order["charge_id"] is None or order["charge_id"] == ch["charge_id"]:
                mark_paid(order, ch["charge_id"])
            if order["charge_id"] == ch["charge_id"]:
                apply_refund_total(order, ch["refunded_total"])
                if ch["refunded_total"] >= order["refunded_amount"]:
                    order["pending_refund"] = 0
                if ch["disputed"]:
                    order["disputed"] = True
            ctx.db.put("orders", key, order)
    return {"status": 200}
