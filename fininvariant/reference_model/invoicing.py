"""Reference invoice arithmetic under an explicit, declared billing policy.

Policy fields (all required, no hidden defaults inside the computation):

    discount_before_tax: bool   apply discounts to the tax base first
    rounding:            str    half_up | half_even | floor | ceil | truncate
    rounding_level:      str    "line" (round per line, then sum) or
                                "invoice" (sum exact values, round once)

Amounts are integer minor units. Percentages are basis points.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from fininvariant.money import allocate, round_minor, to_minor


@dataclass(frozen=True)
class Policy:
    discount_before_tax: bool
    rounding: str
    rounding_level: str

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Policy:
        if d["rounding_level"] not in ("line", "invoice"):
            raise ValueError("rounding_level must be line or invoice")
        return cls(bool(d["discount_before_tax"]), str(d["rounding"]), str(d["rounding_level"]))


@dataclass(frozen=True)
class InvoiceTotals:
    subtotal: int
    discount: int
    tax: int
    total: int
    credit_applied: int
    amount_due: int

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


def line_amount(line: dict[str, Any], currency: str) -> int:
    """A line is ``unit_amount`` (int minor units) or ``unit_price`` (decimal string)."""
    if "unit_amount" in line:
        unit = int(line["unit_amount"])
    else:
        unit = to_minor(str(line["unit_price"]), currency)
    return unit * int(line["quantity"])


def compute_invoice(
    lines: list[dict[str, Any]],
    policy: Policy,
    *,
    percent_off_bps: int = 0,
    amount_off: int = 0,
    tax_rate_bps: int = 0,
    credit_balance: int = 0,
    currency: str = "USD",
) -> InvoiceTotals:
    """Compute invoice totals. ``lines`` items carry ``unit_amount`` and ``quantity``."""
    amounts = [line_amount(ln, currency) for ln in lines]
    subtotal = sum(amounts)
    rnd = policy.rounding

    # Discount.
    if percent_off_bps:
        if policy.rounding_level == "line":
            line_disc = [
                round_minor(Decimal(a) * percent_off_bps / Decimal(10_000), rnd) for a in amounts
            ]
            discount = sum(line_disc)
        else:
            discount = round_minor(Decimal(subtotal) * percent_off_bps / Decimal(10_000), rnd)
            line_disc = allocate(discount, amounts) if amounts else []
    else:
        discount = min(amount_off, subtotal)
        line_disc = allocate(discount, amounts) if amounts else []
    discount = min(discount, subtotal)

    # Tax.
    if policy.discount_before_tax:
        bases = [a - d for a, d in zip(amounts, line_disc, strict=True)]
    else:
        bases = list(amounts)
    if policy.rounding_level == "line":
        tax = sum(round_minor(Decimal(b) * tax_rate_bps / Decimal(10_000), rnd) for b in bases)
    else:
        tax = round_minor(Decimal(sum(bases)) * tax_rate_bps / Decimal(10_000), rnd)

    total = subtotal - discount + tax
    credit_applied = max(0, min(credit_balance, total))
    return InvoiceTotals(subtotal, discount, tax, total, credit_applied, total - credit_applied)
