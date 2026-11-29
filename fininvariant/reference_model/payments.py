"""Reference payment state derived from provider ground truth.

Given the provider's canonical records for one payment, the reference model
computes captured, refunded and disputed totals and the state a correct local
mirror converges to once all events are processed (or reconciled).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def payment_totals(records: Iterable[dict[str, Any]], charge_id: str) -> dict[str, int]:
    captured = refunded = disputed = 0
    for r in records:
        if r.get("source") != "provider" or r.get("charge_id") != charge_id:
            continue
        t = r.get("type")
        if t == "capture.succeeded" or (t == "charge.succeeded" and r.get("captured", True)):
            captured += int(r["amount"])
        elif t == "refund.succeeded":
            refunded += int(r["amount"])
        elif t == "dispute.created":
            disputed += int(r["amount"])
    return {"captured": captured, "refunded": refunded, "disputed": disputed}


def expected_status(totals: dict[str, int]) -> str:
    if totals["captured"] == 0:
        return "pending"
    if totals["refunded"] >= totals["captured"]:
        return "refunded"
    if totals["refunded"] > 0:
        return "partially_refunded"
    return "paid"
