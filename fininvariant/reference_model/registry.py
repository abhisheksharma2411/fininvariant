"""Named reference models usable from ``reference`` invariants.

Each model is ``fn(row, trace, params) -> expected value | None``. ``None``
means the row carries too little information for the model to judge it, which
is recorded as "not applicable" (never as a pass). Models read only inputs the
row or the trace records; they never read the field under test.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fininvariant.money import to_minor
from fininvariant.reference_model.calendar import period_end
from fininvariant.reference_model.invoicing import Policy, compute_invoice
from fininvariant.reference_model.payments import expected_status, payment_totals
from fininvariant.reference_model.proration import proration
from fininvariant.trace import Trace

Model = Callable[[dict[str, Any], Trace, dict[str, Any]], Any]


def _invoice(row: dict[str, Any], trace: Trace) -> dict[str, int] | None:
    inputs = row.get("inputs")
    if not isinstance(inputs, dict) or "lines" not in inputs:
        return None
    policy = Policy.from_dict(trace.config["billing_policy"])
    totals = compute_invoice(
        inputs["lines"],
        policy,
        percent_off_bps=int(inputs.get("percent_off_bps", 0)),
        amount_off=int(inputs.get("amount_off", 0)),
        tax_rate_bps=int(inputs.get("tax_rate_bps", 0)),
        credit_balance=int(inputs.get("credit_balance", 0)),
        currency=str(row.get("currency", inputs.get("currency", "USD"))),
    )
    return totals.as_dict()


def _invoice_field(name: str) -> Model:
    def model(row: dict[str, Any], trace: Trace, params: dict[str, Any]) -> Any:
        t = _invoice(row, trace)
        return None if t is None else t[name]

    return model


def _payment_status(row: dict[str, Any], trace: Trace, params: dict[str, Any]) -> Any:
    cid = row.get("charge_id")
    if not cid:
        return None
    return expected_status(payment_totals(trace.records, cid))


def _refunded_total(row: dict[str, Any], trace: Trace, params: dict[str, Any]) -> Any:
    cid = row.get("charge_id")
    if not cid:
        return None
    return payment_totals(trace.records, cid)["refunded"]


def _proration_net(row: dict[str, Any], trace: Trace, params: dict[str, Any]) -> Any:
    p = row.get("proration_inputs")
    if not isinstance(p, dict):
        return None
    pol = trace.config["billing_policy"]
    return proration(
        int(p["old_price"]),
        int(p["new_price"]),
        int(p["period_start"]),
        int(p["period_end"]),
        int(p["change_at"]),
        time_basis=pol["proration_time_basis"],
        rounding=pol["rounding"],
    )["net"]


def _period_end(row: dict[str, Any], trace: Trace, params: dict[str, Any]) -> Any:
    if "current_period_start" not in row or "anchor_day" not in row:
        return None
    return period_end(
        int(row["current_period_start"]), int(row["anchor_day"]), int(row.get("interval_months", 1))
    )


def _usage_total(row: dict[str, Any], trace: Trace, params: dict[str, Any]) -> Any:
    """Distinct usage records (by usage_id) whose event time falls in the period."""
    sub = row.get("subscription_id")
    start, end = row.get("period_start"), row.get("period_end")
    if sub is None or start is None or end is None:
        return None
    seen: dict[str, int] = {}
    for r in trace.records:
        if (
            r.get("type") == "usage.reported"
            and r.get("subscription_id") == sub
            and int(start) <= int(r["event_time"]) < int(end)
        ):
            seen.setdefault(str(r["usage_id"]), int(r["quantity"]))
    return sum(seen.values())


def _order_amount(row: dict[str, Any], trace: Trace, params: dict[str, Any]) -> Any:
    """Minor-unit amount implied by the client's checkout request (decimal price string)."""
    for r in trace.records:
        if r.get("type") == "request.sent" and r.get("op") == params.get("op", "checkout"):
            a = r.get("args", {})
            if a.get("order_id") == row.get("id") and a.get("tenant") == row.get("tenant"):
                return to_minor(str(a["price"]), str(a["currency"])) * int(a.get("quantity", 1))
    return None


MODELS: dict[str, Model] = {
    "order_amount": _order_amount,
    "invoice_subtotal": _invoice_field("subtotal"),
    "invoice_discount": _invoice_field("discount"),
    "invoice_tax": _invoice_field("tax"),
    "invoice_total": _invoice_field("total"),
    "invoice_credit_applied": _invoice_field("credit_applied"),
    "invoice_amount_due": _invoice_field("amount_due"),
    "payment_status": _payment_status,
    "refunded_total": _refunded_total,
    "proration_net": _proration_net,
    "subscription_period_end": _period_end,
    "usage_total": _usage_total,
}
