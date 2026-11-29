"""Provider-emulator core: a canonical payment store plus fault injection.

Native adapters (``stripe_like``, ``paddle_like``, ``paypal_like``) translate
their own request/response/event formats onto this store. The store writes the
provider-independent canonical records that invariants are written against,
so the same invariant files apply to every adapter.

No adapter talks to a network or to a real provider. All behaviour is local,
deterministic and driven by the harness clock.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

Emit = Callable[..., dict[str, Any]]


class ProviderError(Exception):
    """An error the provider API returns to the caller."""

    def __init__(self, type_: str, message: str, status: int = 400) -> None:
        super().__init__(f"{type_}: {message}")
        self.type = type_
        self.message = message
        self.status = status

    def to_json(self) -> dict[str, Any]:
        return {"type": self.type, "message": self.message, "status": self.status}


class AmbiguousTimeout(Exception):
    """The caller sees a timeout. ``applied`` says whether the effect happened."""

    def __init__(self, applied: bool) -> None:
        super().__init__("timeout")
        self.applied = applied


@dataclass
class NativeEvent:
    event_id: str
    event_type: str
    created: int
    payload: dict[str, Any]
    canonical_type: str
    tenant: str | None
    order_ref: str | None = None


@dataclass
class IdemEntry:
    fingerprint: str
    outcome: tuple[str, Any]
    created: int
    retention: int


def fingerprint(method: str, args: dict[str, Any]) -> str:
    blob = json.dumps({"m": method, "a": args}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def hmac_hex(secret: str, message: str) -> str:
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


@dataclass
class Store:
    """Canonical provider state. Amounts are integer minor units."""

    charges: dict[str, dict[str, Any]] = field(default_factory=dict)
    refunds: dict[str, dict[str, Any]] = field(default_factory=dict)
    disputes: dict[str, dict[str, Any]] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)

    def next_id(self, prefix: str) -> str:
        n = self.counters.get(prefix, 0) + 1
        self.counters[prefix] = n
        return f"{prefix}{n:05d}"

    def tables(self) -> dict[str, dict[str, dict[str, Any]]]:
        return {"charges": self.charges, "refunds": self.refunds, "disputes": self.disputes}


class Emulator:
    """Base class. Subclasses implement ``_dispatch`` and native event shapes."""

    name = "base"
    profile: dict[str, Any] = {}

    def __init__(self, emit: Emit, secret: str = "whsec_test_fininvariant") -> None:
        self.store = Store()
        self.emit = emit
        self.secret = secret
        self.outbox: list[NativeEvent] = []
        self.idem: dict[str, IdemEntry] = {}
        self.calls = 0
        self._last_ref: str | None = None
        self.pending: list[tuple[int, Callable[[int], None]]] = []

    # -- public API used by the harness ------------------------------------

    def call(self, method: str, args: dict[str, Any], now: int, fault: str | None = None) -> Any:
        """Execute one API call. ``fault`` is injected by the harness:
        timeout_before (not applied), timeout_after (applied, caller sees a
        timeout) or error_500 (not applied)."""
        self.run_due(now)
        self.calls += 1
        key = self.idempotency_key(method, args)
        if fault == "timeout_before":
            raise AmbiguousTimeout(applied=False)
        if fault == "error_500":
            raise ProviderError("api_error", "simulated provider 500", 500)
        if key is not None:
            outcome = self._idempotent(method, args, key, now)
        else:
            outcome = self._run(method, args, now)
        if fault == "timeout_after":
            raise AmbiguousTimeout(applied=True)
        kind, val = outcome
        if kind == "error":
            raise val
        return val

    def run_due(self, now: int) -> None:
        """Run deferred provider-side transitions that are due by ``now``."""
        due = sorted((p for p in self.pending if p[0] <= now), key=lambda p: p[0])
        self.pending = [p for p in self.pending if p[0] > now]
        for at, fn in due:
            fn(at)

    def drain_outbox(self) -> list[NativeEvent]:
        out, self.outbox = self.outbox, []
        return out

    def snapshot(self) -> dict[str, dict[str, dict[str, Any]]]:
        return self.store.tables()

    # -- idempotency ---------------------------------------------------------

    def idempotency_key(self, method: str, args: dict[str, Any]) -> str | None:
        return None

    def _idempotent(self, method: str, args: dict[str, Any], key: str, now: int) -> tuple[str, Any]:
        self.idem = {k: e for k, e in self.idem.items() if now - e.created < e.retention}
        clean = {k: v for k, v in args.items() if k not in ("idempotency_key", "request_id")}
        fp = fingerprint(method, clean)
        entry = self.idem.get(key)
        if entry is not None:
            if entry.fingerprint != fp:
                return (
                    "error",
                    ProviderError("idempotency_error", "key reused with different parameters"),
                )
            return entry.outcome
        outcome = self._run(method, args, now)
        # Stripe-like: nothing is saved when the request fails validation (S1).
        if not (outcome[0] == "error" and outcome[1].type == "invalid_request"):
            by_method = self.profile.get("idempotency_retention_by_method_s", {})
            retention = int(by_method.get(method, self.profile.get("idempotency_retention_s", 0)))
            self.idem[key] = IdemEntry(fp, outcome, now, retention)
        return outcome

    def _run(self, method: str, args: dict[str, Any], now: int) -> tuple[str, Any]:
        try:
            return ("ok", self._dispatch(method, args, now))
        except ProviderError as exc:
            return ("error", exc)

    def _dispatch(self, method: str, args: dict[str, Any], now: int) -> Any:
        raise NotImplementedError

    # -- canonical transitions shared by all adapters -----------------------

    def _charge(
        self,
        *,
        tenant: str,
        order_id: str | None,
        amount: int,
        currency: str,
        capture: bool,
        idem: str | None,
        now: int,
        prefix: str,
        decline: bool = False,
    ) -> dict[str, Any]:
        if amount <= 0:
            raise ProviderError("invalid_request", "amount must be positive")
        cid = self.store.next_id(prefix)
        if decline:
            self.emit(
                now,
                "provider",
                "charge.failed",
                charge_id=cid,
                order_id=order_id,
                tenant=tenant,
                amount=amount,
                currency=currency,
                idempotency_key=idem,
                provider=self.name,
                order_ref=self._ref(locals()),
            )
            raise ProviderError("card_declined", "the card was declined", 402)
        ch = {
            "id": cid,
            "tenant": tenant,
            "order_id": order_id,
            "order_ref": f"{tenant}/{order_id}",
            "amount": amount,
            "currency": currency,
            "authorized": amount,
            "captured": amount if capture else 0,
            "refunded": 0,
            "disputed": 0,
            "status": "succeeded" if capture else "requires_capture",
            "created": now,
            "idempotency_key": idem,
        }
        self.store.charges[cid] = ch
        self.emit(
            now,
            "provider",
            "charge.succeeded",
            charge_id=cid,
            order_id=order_id,
            tenant=tenant,
            amount=amount if capture else 0,
            authorized=amount,
            currency=currency,
            captured=capture,
            idempotency_key=idem,
            provider=self.name,
            order_ref=self._ref(locals()),
        )
        return ch

    def _capture(self, cid: str, amount: int | None, now: int) -> dict[str, Any]:
        ch = self._get(cid)
        if ch["status"] != "requires_capture":
            raise ProviderError("invalid_state", f"charge {cid} is not capturable")
        amt = ch["authorized"] if amount is None else amount
        if amt <= 0 or amt > ch["authorized"]:
            raise ProviderError("invalid_request", "capture amount exceeds authorized amount")
        ch["captured"] = amt
        ch["status"] = "succeeded"
        self.emit(
            now,
            "provider",
            "capture.succeeded",
            charge_id=cid,
            order_id=ch["order_id"],
            tenant=ch["tenant"],
            amount=amt,
            currency=ch["currency"],
            provider=self.name,
            order_ref=self._ref(locals()),
        )
        return ch

    def _refund(
        self, cid: str, amount: int | None, now: int, prefix: str, refund_ref: str | None = None
    ) -> dict[str, Any]:
        ch = self._get(cid)
        remaining = ch["captured"] - ch["refunded"]
        amt = remaining if amount is None else amount
        if amt <= 0 or amt > remaining:
            self.emit(
                now,
                "provider",
                "refund.failed",
                charge_id=cid,
                order_id=ch["order_id"],
                tenant=ch["tenant"],
                amount=amt,
                currency=ch["currency"],
                provider=self.name,
                order_ref=self._ref(locals()),
            )
            raise ProviderError(
                "invalid_request", f"refund {amt} exceeds remaining refundable amount {remaining}"
            )
        rid = self.store.next_id(prefix)
        ch["refunded"] += amt
        ch["status"] = "refunded" if ch["refunded"] == ch["captured"] else "partially_refunded"
        rf = {
            "id": rid,
            "charge_id": cid,
            "tenant": ch["tenant"],
            "order_id": ch["order_id"],
            "order_ref": ch["order_ref"],
            "amount": amt,
            "currency": ch["currency"],
            "created": now,
            "status": "succeeded",
            "ref": refund_ref,
        }
        self.store.refunds[rid] = rf
        self.emit(
            now,
            "provider",
            "refund.succeeded",
            charge_id=cid,
            refund_id=rid,
            order_id=ch["order_id"],
            tenant=ch["tenant"],
            amount=amt,
            currency=ch["currency"],
            provider=self.name,
            order_ref=self._ref(locals()),
        )
        return rf

    def _dispute(self, cid: str, now: int, prefix: str) -> dict[str, Any]:
        ch = self._get(cid)
        amt = ch["captured"] - ch["refunded"] if ch["captured"] > ch["refunded"] else ch["captured"]
        did = self.store.next_id(prefix)
        ch["disputed"] += amt
        d = {
            "id": did,
            "charge_id": cid,
            "tenant": ch["tenant"],
            "order_id": ch["order_id"],
            "order_ref": ch["order_ref"],
            "amount": amt,
            "currency": ch["currency"],
            "created": now,
            "status": "needs_response",
        }
        self.store.disputes[did] = d
        self.emit(
            now,
            "provider",
            "dispute.created",
            charge_id=cid,
            dispute_id=did,
            order_id=ch["order_id"],
            tenant=ch["tenant"],
            amount=amt,
            currency=ch["currency"],
            provider=self.name,
            order_ref=self._ref(locals()),
        )
        return d

    def _ref(self, scope: dict[str, Any]) -> str | None:
        ch = scope.get("ch")
        if isinstance(ch, dict):
            ref = f"{ch['tenant']}/{ch['order_id']}"
        else:
            ref = f"{scope.get('tenant')}/{scope.get('order_id')}"
        self._last_ref = ref
        return ref

    def _get(self, cid: str) -> dict[str, Any]:
        ch = self.store.charges.get(cid)
        if ch is None:
            raise ProviderError("resource_missing", f"no such charge {cid}", 404)
        return ch

    # -- native webhook formatting (per adapter) -----------------------------

    def queue_event(self, ev: NativeEvent) -> None:
        if ev.order_ref is None:
            ev.order_ref = self._last_ref
        self.outbox.append(ev)

    def sign(self, body: str, ts: int, secret: str | None = None) -> dict[str, str]:
        raise NotImplementedError

    def simulate_dispute(self, cid: str, now: int) -> None:
        """Harness-only: the cardholder disputes charge ``cid``."""
        raise NotImplementedError

    def forge_success(
        self, order_id: str, tenant: str, amount: int, currency: str, now: int
    ) -> NativeEvent:
        """Harness-only: a native-looking success event for no real charge."""
        raise NotImplementedError

    def render(self, ev: NativeEvent) -> str:
        return json.dumps(ev.payload, sort_keys=True, separators=(",", ":"))
