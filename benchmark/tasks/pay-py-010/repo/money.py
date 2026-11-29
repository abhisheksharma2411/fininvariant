"""Money helpers: integer minor units, ISO 4217 exponents."""

from decimal import ROUND_HALF_UP, Decimal

EXPONENT = {"USD": 2, "EUR": 2, "GBP": 2, "JPY": 0, "KRW": 0, "KWD": 3, "BHD": 3}


def to_minor(price: str, currency: str) -> int:
    scaled = Decimal(price).scaleb(EXPONENT[currency])
    return int(scaled.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def from_minor(amount: int, currency: str) -> str:
    e = EXPONENT[currency]
    return f"{Decimal(amount).scaleb(-e):.{e}f}"
