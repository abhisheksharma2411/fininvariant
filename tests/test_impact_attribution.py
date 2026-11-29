from types import SimpleNamespace
from typing import Any

from fininvariant.verification.checker import Impact, Violation
from fininvariant.verification.evaluate import EvalReport


def _scenario(*violations: Violation) -> Any:
    return SimpleNamespace(check=SimpleNamespace(violations=list(violations)))


def _v(inv: str, *impacts: Impact) -> Violation:
    return Violation(inv, "critical", "reference", "", {}, list(impacts))


def test_same_error_booked_by_two_invariants_counts_once() -> None:
    # Review finding: invoice tax and invoice total both book the same
    # overbilling; the plain sum doubled it.
    s1 = _scenario(
        _v("invoice_tax_matches_policy", Impact("USD", 100, "overbilling")),
        _v("invoice_total_matches_policy", Impact("USD", 100, "overbilling")),
    )
    s2 = _scenario(_v("invoice_total_matches_policy", Impact("USD", 30, "overbilling")))
    rep = EvalReport([s1, s2])  # type: ignore[list-item]
    assert rep.impacts() == {"overbilling": {"USD": 230}}
    assert rep.impacts_once() == {"overbilling": {"USD": 130}}


def test_cells_are_per_category_and_currency() -> None:
    s = _scenario(
        _v("a", Impact("USD", 5, "overbilling"), Impact("USD", 7, "overbilling")),
        _v("b", Impact("EUR", 9, "overbilling"), Impact("USD", 3, "underbilling")),
    )
    rep = EvalReport([s])  # type: ignore[list-item]
    assert rep.impacts_once() == {
        "overbilling": {"USD": 12, "EUR": 9},
        "underbilling": {"USD": 3},
    }
