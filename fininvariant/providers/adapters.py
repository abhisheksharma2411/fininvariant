"""Native adapters: Stripe-like, Paddle-like and PayPal-like emulators.

Each adapter imitates the *public, documented semantics* of one provider family
(request shape, idempotency mechanism, event names, signature scheme, amount
encoding). None reuses provider code. Every parameter in ``PROFILE`` names the
claim id it rests on in docs/provider_semantics.md, where the official source
is quoted. Documented simplifications are listed there as well; the most
important is that the PayPal-like adapter signs with HMAC instead of PayPal's
certificate-based RSA scheme, while keeping the documented message layout and
the verify-via-API flow.
"""

from __future__ import annotations

import zlib
from datetime import UTC, datetime
from typing import Any

from fininvariant.money import from_minor, to_minor
from fininvariant.providers.base import Emulator, NativeEvent, ProviderError, hmac_hex


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class StripeLike(Emulator):
    name = "stripe_like"
    profile: dict[str, Any] = {
        "idempotency_header": "Idempotency-Key",  # S1
        "idempotency_retention_s": 24 * 3600,  # S2 (keys may be pruned after 24h)
        "signature_header": "Stripe-Signature",  # S4
        "signature_tolerance_s": 300,  # S5 (library default)
        "ordering_guaranteed": False,  # S6
        "duplicates_possible": True,  # S7
        "currency_case": "lower",
    }

    def idempotency_key(self, method: str, args: dict[str, Any]) -> str | None:
        k = args.get("idempotency_key")
        return None if k is None else f"{args.get('account')}:{k}"

    def _pi(self, ch: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": ch["id"],
            "object": "payment_intent",
            "amount": ch["authorized"],
            "amount_received": ch["captured"],
            "amount_capturable": ch["authorized"] if ch["status"] == "requires_capture" else 0,
            "amount_refunded": ch["refunded"],
            "currency": ch["currency"].lower(),
            "status": "succeeded"
            if ch["status"] in ("succeeded", "refunded", "partially_refunded")
            else ch["status"],
            "metadata": {"order_id": ch["order_id"]},
            "created": ch["created"],
            "disputed": ch["disputed"] > 0,
            "amount_disputed": ch["disputed"],
        }

    def _event(
        self, type_: str, obj: dict[str, Any], now: int, canonical: str, tenant: str
    ) -> None:
        eid = self.store.next_id("evt_")
        self.queue_event(
            NativeEvent(
                eid,
                type_,
                now,
                {
                    "id": eid,
                    "object": "event",
                    "type": type_,
                    "created": now,
                    "account": tenant,
                    "data": {"object": obj},
                },
                canonical,
                tenant,
            )
        )

    def _dispatch(self, method: str, a: dict[str, Any], now: int) -> Any:
        tenant = a.get("account", "acct_default")
        if method == "payment_intents.create":
            cur = str(a["currency"]).upper()
            ch = self._charge(
                tenant=tenant,
                order_id=(a.get("metadata") or {}).get("order_id"),
                amount=int(a["amount"]),
                currency=cur,
                capture=a.get("capture_method", "automatic") == "automatic",
                idem=a.get("idempotency_key"),
                now=now,
                prefix="pi_",
                decline=a.get("payment_method") == "pm_card_chargeDeclined",
            )
            pi = self._pi(ch)
            if ch["status"] == "succeeded":
                self._event("payment_intent.succeeded", pi, now, "charge.succeeded", tenant)
            else:
                self._event(
                    "payment_intent.amount_capturable_updated", pi, now, "charge.authorized", tenant
                )
            return pi
        if method == "payment_intents.capture":
            ch = self._capture(a["id"], a.get("amount_to_capture"), now)
            pi = self._pi(ch)
            self._event("payment_intent.succeeded", pi, now, "capture.succeeded", ch["tenant"])
            return pi
        if method == "payment_intents.retrieve":
            ch = self._get(a["id"])
            if ch["tenant"] != tenant:
                raise ProviderError("resource_missing", "no such payment_intent", 404)
            return self._pi(ch)
        if method == "payment_intents.list":
            rows = [
                c
                for c in self.store.charges.values()
                if c["tenant"] == tenant
                and (a.get("order_id") is None or c["order_id"] == a.get("order_id"))
            ]
            return {"object": "list", "data": [self._pi(c) for c in rows]}
        if method == "refunds.create":
            ch = self._get(a["payment_intent"])
            rf = self._refund(ch["id"], a.get("amount"), now, "re_")
            obj = {
                "id": ch["id"],
                "object": "charge",
                "amount": ch["captured"],
                "amount_refunded": ch["refunded"],
                "payment_intent": ch["id"],
                "currency": ch["currency"].lower(),
                "metadata": {"order_id": ch["order_id"]},
                "refunded": ch["refunded"] == ch["captured"],
            }
            self._event("charge.refunded", obj, now, "refund.succeeded", ch["tenant"])
            return {
                "id": rf["id"],
                "object": "refund",
                "amount": rf["amount"],
                "payment_intent": ch["id"],
                "status": "succeeded",
            }
        raise ProviderError("invalid_request", f"unknown method {method}", 404)

    def simulate_dispute(self, cid: str, now: int) -> None:
        d = self._dispute(cid, now, "dp_")
        ch = self._get(cid)
        self._event(
            "charge.dispute.created",
            {
                "id": d["id"],
                "object": "dispute",
                "charge": cid,
                "payment_intent": cid,
                "amount": d["amount"],
                "currency": ch["currency"].lower(),
                "status": "needs_response",
            },
            now,
            "dispute.created",
            ch["tenant"],
        )

    def forge_success(
        self, order_id: str, tenant: str, amount: int, currency: str, now: int
    ) -> NativeEvent:
        fid = f"pi_forged{now}"
        obj = {
            "id": fid,
            "object": "payment_intent",
            "amount": amount,
            "amount_received": amount,
            "currency": currency.lower(),
            "status": "succeeded",
            "metadata": {"order_id": order_id},
            "created": now,
        }
        return NativeEvent(
            f"evt_forged{now}",
            "payment_intent.succeeded",
            now,
            {
                "id": f"evt_forged{now}",
                "object": "event",
                "type": "payment_intent.succeeded",
                "created": now,
                "account": tenant,
                "data": {"object": obj},
            },
            "forged",
            tenant,
            f"{tenant}/{order_id}",
        )

    def sign(self, body: str, ts: int, secret: str | None = None) -> dict[str, str]:
        sig = hmac_hex(secret or self.secret, f"{ts}.{body}")
        return {"Stripe-Signature": f"t={ts},v1={sig}"}


class PaddleLike(Emulator):
    name = "paddle_like"
    profile: dict[str, Any] = {
        "idempotency_header": None,  # P6
        "idempotency_retention_s": 0,
        "signature_header": "Paddle-Signature",  # P1
        "signature_tolerance_s": 5,  # P2
        "ordering_guaranteed": False,  # P3
        "duplicates_possible": True,  # P3
        "refund_approval_delay_s": 600,  # P8 (sandbox approves refunds every 10 minutes)
        "one_pending_adjustment": True,  # P8 (no new adjustment while one awaits approval)
        "amount_encoding": "string_lowest_denomination",  # P5
    }

    def __init__(self, *a: Any, **k: Any) -> None:
        super().__init__(*a, **k)
        self.pending_refund: dict[str, int] = {}

    def _txn(self, ch: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": ch["id"],
            "status": "completed" if ch["captured"] else "billed",
            "currency_code": ch["currency"],
            "custom_data": {"order_id": ch["order_id"]},
            "details": {
                "totals": {"grand_total": str(ch["amount"]), "refunded": str(ch["refunded"])}
            },
            "billed_at": _iso(ch["created"]),
        }

    def _event(
        self, type_: str, data: dict[str, Any], now: int, canonical: str, tenant: str
    ) -> None:
        eid = self.store.next_id("evt_")
        self.queue_event(
            NativeEvent(
                eid,
                type_,
                now,
                {
                    "event_id": eid,
                    "event_type": type_,
                    "occurred_at": _iso(now),
                    "notification_id": self.store.next_id("ntf_"),
                    "account": tenant,
                    "data": data,
                },
                canonical,
                tenant,
            )
        )

    def _dispatch(self, method: str, a: dict[str, Any], now: int) -> Any:
        tenant = a.get("account", "acct_default")
        if method == "transactions.create":
            items = a["items"]
            cur = str(a["currency_code"]).upper()
            total = sum(
                int(it["unit_price"]["amount"]) * int(it.get("quantity", 1)) for it in items
            )
            ch = self._charge(
                tenant=tenant,
                order_id=(a.get("custom_data") or {}).get("order_id"),
                amount=total,
                currency=cur,
                capture=True,
                idem=None,
                now=now,
                prefix="txn_",
                decline=a.get("payment_method") == "declined",
            )
            txn = self._txn(ch)
            self._event("transaction.completed", txn, now, "charge.succeeded", tenant)
            return txn
        if method == "transactions.get":
            ch = self._get(a["id"])
            if ch["tenant"] != tenant:
                raise ProviderError("not_found", "transaction not found", 404)
            return self._txn(ch)
        if method == "transactions.list":
            rows = [
                c
                for c in self.store.charges.values()
                if c["tenant"] == tenant
                and (a.get("order_id") is None or c["order_id"] == a.get("order_id"))
            ]
            return {"data": [self._txn(c) for c in rows]}
        if method == "adjustments.create":
            if a.get("action") != "refund":
                raise ProviderError("bad_request", "only refund adjustments are emulated")
            ch = self._get(a["transaction_id"])
            if self.pending_refund.get(ch["id"], 0) > 0:
                raise ProviderError(
                    "adjustment_pending_approval",
                    "an adjustment for this transaction is pending approval",
                )
            remaining = ch["captured"] - ch["refunded"]
            amt = remaining if a.get("type") == "full" else int(a["amount"])
            if amt <= 0 or amt > remaining:
                raise ProviderError(
                    "adjustment_total_amount_above_remaining_allowed",
                    f"adjustment {amt} exceeds remaining {remaining}",
                )
            adj_id = self.store.next_id("adj_")
            self.pending_refund[ch["id"]] = self.pending_refund.get(ch["id"], 0) + amt
            adj = {
                "id": adj_id,
                "transaction_id": ch["id"],
                "action": "refund",
                "status": "pending_approval",
                "currency_code": ch["currency"],
                "totals": {"total": str(amt)},
                "custom_data": {"order_id": ch["order_id"]},
            }
            self._event("adjustment.created", adj, now, "refund.requested", ch["tenant"])
            delay = int(self.profile["refund_approval_delay_s"])

            def approve(
                at: int, ch: dict[str, Any] = ch, amt: int = amt, adj: dict[str, Any] = adj
            ) -> None:
                self.pending_refund[ch["id"]] -= amt
                self._refund(ch["id"], amt, at, "rfd_", refund_ref=adj["id"])
                self._event(
                    "adjustment.updated",
                    {**adj, "status": "approved"},
                    at,
                    "refund.succeeded",
                    ch["tenant"],
                )

            self.pending.append((now + delay, approve))
            return adj
        raise ProviderError("bad_request", f"unknown method {method}", 404)

    def simulate_dispute(self, cid: str, now: int) -> None:
        d = self._dispute(cid, now, "dsp_")
        ch = self._get(cid)
        self._event(
            "adjustment.created",
            {
                "id": d["id"],
                "transaction_id": cid,
                "action": "chargeback",
                "status": "approved",
                "currency_code": ch["currency"],
                "totals": {"total": str(d["amount"])},
                "custom_data": {"order_id": ch["order_id"]},
            },
            now,
            "dispute.created",
            ch["tenant"],
        )

    def forge_success(
        self, order_id: str, tenant: str, amount: int, currency: str, now: int
    ) -> NativeEvent:
        data = {
            "id": f"txn_forged{now}",
            "status": "completed",
            "currency_code": currency,
            "custom_data": {"order_id": order_id},
            "details": {"totals": {"grand_total": str(amount), "refunded": "0"}},
            "billed_at": _iso(now),
        }
        return NativeEvent(
            f"evt_forged{now}",
            "transaction.completed",
            now,
            {
                "event_id": f"evt_forged{now}",
                "event_type": "transaction.completed",
                "occurred_at": _iso(now),
                "notification_id": f"ntf_forged{now}",
                "account": tenant,
                "data": data,
            },
            "forged",
            tenant,
            f"{tenant}/{order_id}",
        )

    def sign(self, body: str, ts: int, secret: str | None = None) -> dict[str, str]:
        sig = hmac_hex(secret or self.secret, f"{ts}:{body}")
        return {"Paddle-Signature": f"ts={ts};h1={sig}"}


class PayPalLike(Emulator):
    name = "paypal_like"
    profile: dict[str, Any] = {
        "idempotency_header": "PayPal-Request-Id",  # Y1
        "idempotency_retention_s": 6 * 3600,  # Y1 Orders v2: 6 hours
        "idempotency_retention_by_method_s": {"captures.refund": 45 * 86400},  # Y1 refunds: 45 days
        "replay_returns_current_state": True,  # Y1
        "signature_headers": [
            "PAYPAL-TRANSMISSION-ID",
            "PAYPAL-TRANSMISSION-TIME",
            "PAYPAL-TRANSMISSION-SIG",
        ],  # Y2
        "verification": "api",  # Y2 verify-webhook-signature
        "amount_encoding": "decimal_string",  # Y6
        "webhook_id": "WH-ID-fininvariant",
    }

    def __init__(self, *a: Any, **k: Any) -> None:
        super().__init__(*a, **k)
        self.orders: dict[str, dict[str, Any]] = {}

    def idempotency_key(self, method: str, args: dict[str, Any]) -> str | None:
        k = args.get("request_id")
        return None if k is None else f"{args.get('account')}:{method}:{k}"

    def _amt(self, minor: int, cur: str) -> dict[str, str]:
        return {"currency_code": cur, "value": from_minor(minor, cur)}

    def _event(
        self, type_: str, rtype: str, res: dict[str, Any], now: int, canonical: str, tenant: str
    ) -> None:
        eid = "WH-" + self.store.next_id("")
        self.queue_event(
            NativeEvent(
                eid,
                type_,
                now,
                {
                    "id": eid,
                    "event_type": type_,
                    "create_time": _iso(now),
                    "resource_type": rtype,
                    "account": tenant,
                    "resource": res,
                },
                canonical,
                tenant,
            )
        )

    def _capture_obj(self, ch: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": ch["id"],
            "status": "COMPLETED"
            if ch["refunded"] == 0
            else ("REFUNDED" if ch["refunded"] == ch["captured"] else "PARTIALLY_REFUNDED"),
            "amount": self._amt(ch["captured"], ch["currency"]),
            "custom_id": ch["order_id"],
            "create_time": _iso(ch["created"]),
            # Simplification: PayPal reports this on refund objects
            # (seller_payable_breakdown.total_refunded_amount); exposed on the
            # capture here so reconciliation can read it in one call.
            "total_refunded_amount": self._amt(ch["refunded"], ch["currency"]),
        }

    def _dispatch(self, method: str, a: dict[str, Any], now: int) -> Any:
        tenant = a.get("account", "acct_default")
        if method == "orders.create":
            pu = a["purchase_units"][0]
            cur = pu["amount"]["currency_code"]
            oid = self.store.next_id("ORD")
            self.orders[oid] = {
                "id": oid,
                "tenant": tenant,
                "custom_id": pu.get("custom_id"),
                "amount": to_minor(pu["amount"]["value"], cur),
                "currency": cur,
                "status": "CREATED",
                "capture_id": None,
            }
            return {"id": oid, "status": "CREATED"}
        if method == "orders.capture":
            o = self.orders.get(a["id"])
            if o is None or o["tenant"] != tenant:
                raise ProviderError("RESOURCE_NOT_FOUND", "order not found", 404)
            if o["status"] == "COMPLETED":
                raise ProviderError("ORDER_ALREADY_CAPTURED", "order already captured", 422)
            ch = self._charge(
                tenant=tenant,
                order_id=o["custom_id"],
                amount=o["amount"],
                currency=o["currency"],
                capture=True,
                idem=a.get("request_id"),
                now=now,
                prefix="CAP",
                decline=a.get("payment_source") == "declined",
            )
            o["status"], o["capture_id"] = "COMPLETED", ch["id"]
            cap = self._capture_obj(ch)
            self._event(
                "PAYMENT.CAPTURE.COMPLETED", "capture", cap, now, "charge.succeeded", tenant
            )
            return {
                "id": o["id"],
                "status": "COMPLETED",
                "purchase_units": [{"payments": {"captures": [cap]}}],
            }
        if method == "captures.get":
            ch = self._get(a["id"])
            if ch["tenant"] != tenant:
                raise ProviderError("RESOURCE_NOT_FOUND", "capture not found", 404)
            return self._capture_obj(ch)
        if method == "captures.list":
            rows = [
                c
                for c in self.store.charges.values()
                if c["tenant"] == tenant
                and (a.get("custom_id") is None or c["order_id"] == a.get("custom_id"))
            ]
            return {"items": [self._capture_obj(c) for c in rows]}
        if method == "captures.refund":
            ch = self._get(a["capture_id"])
            amt = None if "amount" not in a else to_minor(a["amount"]["value"], ch["currency"])
            rf = self._refund(ch["id"], amt, now, "RF")
            res = {
                "id": rf["id"],
                "status": "COMPLETED",
                "amount": self._amt(rf["amount"], ch["currency"]),
                "custom_id": ch["order_id"],
                "links": [{"rel": "up", "href": f"/v2/payments/captures/{ch['id']}"}],
            }
            self._event(
                "PAYMENT.CAPTURE.REFUNDED", "refund", res, now, "refund.succeeded", ch["tenant"]
            )
            return res
        if method == "notifications.verify_webhook_signature":
            body = str(a.get("webhook_event", ""))
            msg = f"{a.get('transmission_id')}|{a.get('transmission_time')}|{a.get('webhook_id')}|{zlib.crc32(body.encode())}"
            ok = a.get("webhook_id") == self.profile["webhook_id"] and a.get(
                "transmission_sig"
            ) == hmac_hex(self.secret, msg)
            return {"verification_status": "SUCCESS" if ok else "FAILURE"}
        raise ProviderError("INVALID_REQUEST", f"unknown method {method}", 404)

    def simulate_dispute(self, cid: str, now: int) -> None:
        d = self._dispute(cid, now, "PP-D-")
        ch = self._get(cid)
        self._event(
            "CUSTOMER.DISPUTE.CREATED",
            "dispute",
            {
                "dispute_id": d["id"],
                "dispute_amount": self._amt(d["amount"], ch["currency"]),
                "disputed_transactions": [{"seller_transaction_id": cid, "custom": ch["order_id"]}],
            },
            now,
            "dispute.created",
            ch["tenant"],
        )

    def forge_success(
        self, order_id: str, tenant: str, amount: int, currency: str, now: int
    ) -> NativeEvent:
        cap = {
            "id": f"CAPforged{now}",
            "status": "COMPLETED",
            "amount": self._amt(amount, currency),
            "custom_id": order_id,
            "create_time": _iso(now),
        }
        return NativeEvent(
            f"WH-forged{now}",
            "PAYMENT.CAPTURE.COMPLETED",
            now,
            {
                "id": f"WH-forged{now}",
                "event_type": "PAYMENT.CAPTURE.COMPLETED",
                "create_time": _iso(now),
                "resource_type": "capture",
                "account": tenant,
                "resource": cap,
            },
            "forged",
            tenant,
            f"{tenant}/{order_id}",
        )

    def sign(self, body: str, ts: int, secret: str | None = None) -> dict[str, str]:
        tid = f"tx-{zlib.crc32((body + str(ts)).encode()):08x}"
        tts = _iso(ts)
        msg = f"{tid}|{tts}|{self.profile['webhook_id']}|{zlib.crc32(body.encode())}"
        return {
            "PAYPAL-TRANSMISSION-ID": tid,
            "PAYPAL-TRANSMISSION-TIME": tts,
            "PAYPAL-TRANSMISSION-SIG": hmac_hex(secret or self.secret, msg),
            "PAYPAL-AUTH-ALGO": "HMAC-SHA256-EMULATED",
        }


EMULATORS: dict[str, type[Emulator]] = {
    "stripe_like": StripeLike,
    "paddle_like": PaddleLike,
    "paypal_like": PayPalLike,
}
