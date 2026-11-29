"""Exact money arithmetic for trusted computations.

Every trusted monetary value in FinInvariant is an integer count of a
currency's minor unit. Conversions from decimal strings go through
:class:`decimal.Decimal` with an explicit rounding mode. Binary floating point
is never used for a trusted amount; :func:`to_minor` rejects ``float`` input.

Currency exponents follow ISO 4217 for the currencies the benchmark uses.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Decimal,
    InvalidOperation,
)

# ISO 4217 minor-unit exponents for the currencies used in the benchmark.
CURRENCY_EXPONENT: dict[str, int] = {
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "CAD": 2,
    "AUD": 2,
    "INR": 2,
    "JPY": 0,
    "KRW": 0,
    "CLP": 0,
    "BHD": 3,
    "KWD": 3,
    "JOD": 3,
    "OMR": 3,
    "TND": 3,
}

ROUNDING_MODES: dict[str, str] = {
    "half_up": ROUND_HALF_UP,
    "half_even": ROUND_HALF_EVEN,
    "floor": ROUND_FLOOR,
    "ceil": ROUND_CEILING,
    "truncate": ROUND_DOWN,
}


class MoneyError(ValueError):
    """Raised for an unsafe or ill-formed monetary operation."""


def exponent(currency: str) -> int:
    try:
        return CURRENCY_EXPONENT[currency.upper()]
    except KeyError as exc:
        raise MoneyError(f"unknown currency {currency!r}") from exc


def to_minor(value: str | int | Decimal, currency: str, rounding: str = "half_up") -> int:
    """Convert a major-unit decimal (``"19.99"``) to integer minor units.

    ``int`` input is interpreted as *major* units. ``float`` is rejected.
    """
    if isinstance(value, (bool, float)):
        raise MoneyError("binary floating point is not accepted for money")
    try:
        d = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise MoneyError(f"not a decimal amount: {value!r}") from exc
    scaled = d.scaleb(exponent(currency))
    return int(scaled.quantize(Decimal(1), rounding=ROUNDING_MODES[rounding]))


def from_minor(amount: int, currency: str) -> str:
    """Render integer minor units as a canonical major-unit decimal string."""
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise MoneyError("minor-unit amounts must be int")
    e = exponent(currency)
    d = Decimal(amount).scaleb(-e)
    return f"{d:.{e}f}"


def round_minor(value: Decimal, rounding: str = "half_up") -> int:
    """Round an exact Decimal number of minor units to an integer."""
    return int(value.quantize(Decimal(1), rounding=ROUNDING_MODES[rounding]))


def apply_rate(amount: int, rate_bps: int, rounding: str = "half_up") -> int:
    """``amount * rate_bps / 10_000`` rounded once. Rates are basis points."""
    return round_minor(Decimal(amount) * Decimal(rate_bps) / Decimal(10_000), rounding)


def allocate(total: int, weights: Sequence[int]) -> list[int]:
    """Split ``total`` proportionally to ``weights`` so the parts sum exactly.

    Largest-remainder method; ties broken by position, so the result is
    deterministic. Used for discount and tax allocation across lines.
    """
    if not weights:
        raise MoneyError("allocate needs at least one weight")
    if any(w < 0 for w in weights):
        raise MoneyError("weights must be non-negative")
    wsum = sum(weights)
    if wsum == 0:
        parts = [0] * len(weights)
        parts[0] = total
        return parts
    sign = -1 if total < 0 else 1
    t = abs(total)
    base = [t * w // wsum for w in weights]
    rema = [(t * w % wsum, -i) for i, w in enumerate(weights)]
    short = t - sum(base)
    for _, neg_i in sorted(rema, reverse=True)[:short]:
        base[-neg_i] += 1
    return [sign * b for b in base]


@dataclass(frozen=True, order=True)
class Money:
    amount: int
    currency: str

    def __post_init__(self) -> None:
        if not isinstance(self.amount, int) or isinstance(self.amount, bool):
            raise MoneyError("Money.amount must be int minor units")
        exponent(self.currency)

    def _same(self, other: Money) -> None:
        if self.currency != other.currency:
            raise MoneyError(f"currency mismatch {self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def __str__(self) -> str:
        return f"{from_minor(self.amount, self.currency)} {self.currency}"
