from datetime import UTC, datetime

from hypothesis import given
from hypothesis import strategies as st

from fininvariant.reference_model.calendar import add_months
from fininvariant.reference_model.invoicing import Policy, compute_invoice
from fininvariant.reference_model.ledger import balances, is_balanced, reverse
from fininvariant.reference_model.proration import proration


def ts(*a):
    return int(datetime(*a, tzinfo=UTC).timestamp())


def test_invoice_hand_computed():
    lines = [{"unit_amount": 1000, "quantity": 3}, {"unit_price": "4.99", "quantity": 1}]
    # subtotal 3499; 10% off -> 349.9 -> 350; tax 8.25% on 3149 -> 259.79 -> 260
    p = Policy(discount_before_tax=True, rounding="half_up", rounding_level="invoice")
    t = compute_invoice(lines, p, percent_off_bps=1000, tax_rate_bps=825, credit_balance=500)
    assert (t.subtotal, t.discount, t.tax, t.total, t.credit_applied, t.amount_due) == (
        3499,
        350,
        260,
        3409,
        500,
        2909,
    )
    # tax before discount: 8.25% of 3499 = 288.67 -> 289
    q = Policy(discount_before_tax=False, rounding="half_up", rounding_level="invoice")
    assert compute_invoice(lines, q, percent_off_bps=1000, tax_rate_bps=825).tax == 289


def test_three_decimal_currency_lines():
    t = compute_invoice(
        [{"unit_price": "1.234", "quantity": 2}], Policy(True, "half_up", "invoice"), currency="KWD"
    )
    assert t.subtotal == 2468


lines_st = st.lists(
    st.fixed_dictionaries({"unit_amount": st.integers(0, 10**6), "quantity": st.integers(1, 20)}),
    min_size=1,
    max_size=8,
)
pol_st = st.builds(
    Policy,
    st.booleans(),
    st.sampled_from(["half_up", "half_even", "floor", "ceil"]),
    st.sampled_from(["line", "invoice"]),
)


@given(
    lines_st,
    pol_st,
    st.integers(0, 10_000),
    st.integers(0, 10**6),
    st.integers(0, 3000),
    st.integers(0, 10**7),
)
def test_invoice_conservation(lines, pol, pct, off, tax, credit):
    t = compute_invoice(
        lines,
        pol,
        percent_off_bps=pct,
        amount_off=0 if pct else off,
        tax_rate_bps=tax,
        credit_balance=credit,
    )
    assert t.total == t.subtotal - t.discount + t.tax
    assert 0 <= t.discount <= t.subtotal
    assert 0 <= t.credit_applied <= min(credit, t.total)
    assert t.amount_due == t.total - t.credit_applied >= 0


def test_end_of_month_anchor():
    jan31 = ts(2028, 1, 31, 12)
    assert add_months(jan31, 1, 31) == ts(2028, 2, 29, 12)  # leap year
    assert add_months(ts(2027, 1, 31, 12), 1, 31) == ts(2027, 2, 28, 12)
    assert add_months(ts(2028, 2, 29, 12), 1, 31) == ts(2028, 3, 31, 12)
    assert add_months(ts(2028, 12, 31), 1, 31) == ts(2029, 1, 31)


@given(st.integers(0, 10**6), st.integers(0, 10**6), st.integers(0, 30 * 86400))
def test_proration_properties(old, new, offset):
    start, end = ts(2028, 3, 1), ts(2028, 3, 31)
    change = min(start + offset, end)
    p = proration(old, new, start, end, change, time_basis="seconds", rounding="half_up")
    assert p["net"] == p["charge"] - p["credit"]
    assert 0 <= p["credit"] <= old and 0 <= p["charge"] <= new
    if change == start:
        assert (p["credit"], p["charge"]) == (old, new)


def test_ledger():
    e = [
        {"account": "cash", "amount": 100, "currency": "USD"},
        {"account": "revenue", "amount": -100, "currency": "USD"},
    ]
    assert is_balanced(e) and is_balanced(e + reverse(e))
    assert balances(e + reverse(e)) == {("cash", "USD"): 0, ("revenue", "USD"): 0}
    assert not is_balanced(e[:1])
