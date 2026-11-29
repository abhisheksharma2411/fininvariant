from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from fininvariant.money import Money, MoneyError, allocate, apply_rate, from_minor, to_minor

CURS = ["USD", "JPY", "KWD", "EUR"]


def test_known_conversions():
    assert to_minor("19.99", "USD") == 1999
    assert to_minor("500", "JPY") == 500
    assert to_minor("1.234", "KWD") == 1234
    assert to_minor("0.005", "USD") == 1  # half up
    assert to_minor("0.005", "USD", "half_even") == 0
    assert from_minor(1999, "USD") == "19.99"
    assert from_minor(5, "KWD") == "0.005"
    assert from_minor(500, "JPY") == "500"


def test_float_rejected():
    with pytest.raises(MoneyError):
        to_minor(19.99, "USD")  # type: ignore[arg-type]
    with pytest.raises(MoneyError):
        Money(1.0, "USD")  # type: ignore[arg-type]


def test_currency_mismatch():
    with pytest.raises(MoneyError):
        Money(1, "USD") + Money(1, "EUR")


@given(st.integers(-(10**12), 10**12), st.sampled_from(CURS))
def test_roundtrip(amount, cur):
    assert to_minor(from_minor(amount, cur), cur) == amount


@given(st.integers(-(10**9), 10**9), st.lists(st.integers(0, 10**6), min_size=1, max_size=12))
def test_allocate_conserves_and_is_fair(total, weights):
    parts = allocate(total, weights)
    assert sum(parts) == total
    wsum = sum(weights)
    if wsum:
        for p, w in zip(parts, weights, strict=False):
            exact = Decimal(abs(total)) * w / wsum
            assert abs(Decimal(abs(p)) - exact) < 1


@given(st.integers(0, 10**9), st.integers(0, 10_000))
def test_apply_rate_bounds(amount, bps):
    r = apply_rate(amount, bps)
    assert 0 <= r <= amount
