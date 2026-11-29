"""Proration reference under a declared policy.

Policy ``time_basis``:

* ``"seconds"``: unused fraction = (period_end - change_at) / (period_end - period_start),
  i.e. actual period length, which makes February periods shorter than March;
* ``"days"``: the same fraction computed on whole UTC days remaining.

The credit for the unused part of the old price and the charge for the
remaining part of the new price are each rounded once with the declared
rounding mode. The net amount is charge - credit (negative means a credit).
"""

from __future__ import annotations

from decimal import Decimal

from fininvariant.money import round_minor

DAY = 86_400


def unused_fraction(period_start: int, period_end: int, change_at: int, time_basis: str) -> Decimal:
    if not period_start <= change_at <= period_end or period_end <= period_start:
        raise ValueError("change must fall inside the period")
    if time_basis == "seconds":
        return Decimal(period_end - change_at) / Decimal(period_end - period_start)
    if time_basis == "days":
        total_days = (period_end - period_start) // DAY
        left_days = (period_end - change_at) // DAY
        return Decimal(left_days) / Decimal(total_days)
    raise ValueError(f"unknown time_basis {time_basis!r}")


def proration(
    old_price: int,
    new_price: int,
    period_start: int,
    period_end: int,
    change_at: int,
    *,
    time_basis: str,
    rounding: str,
) -> dict[str, int]:
    f = unused_fraction(period_start, period_end, change_at, time_basis)
    credit = round_minor(Decimal(old_price) * f, rounding)
    charge = round_minor(Decimal(new_price) * f, rounding)
    return {"credit": credit, "charge": charge, "net": charge - credit}
