from decimal import Decimal

import pytest

from fininvariant.spec.expr import ExprError, check_syntax, evaluate

ROW = {"row": {"total": 120, "lines": [{"a": 50}, {"a": 70}], "status": "paid", "x": None}}


def test_arith_and_paths():
    assert evaluate({"eq": ["$row.total", {"sum": "$row.lines[*].a"}]}, ROW)
    assert evaluate({"sub": [10, 3, 2]}, {}) == 5
    assert evaluate({"div": [1, 4]}, {}) == Decimal("0.25")
    assert evaluate({"in": ["$row.status", ["paid", "open"]]}, ROW)
    assert evaluate({"coalesce": ["$row.x", 7]}, ROW) == 7
    assert evaluate({"all": {"over": "$row.lines", "as": "l", "test": {"gt": ["$l.a", 10]}}}, ROW)
    assert (
        evaluate(
            {"len": {"filter": {"over": "$row.lines", "as": "l", "test": {"gt": ["$l.a", 60]}}}},
            ROW,
        )
        == 1
    )
    assert evaluate({"lit": "$not_a_var"}, {}) == "$not_a_var"


def test_floats_and_unknowns_rejected():
    with pytest.raises(ExprError):
        evaluate(1.5, {})
    with pytest.raises(ExprError):
        evaluate({"add": [1, "$row.f"]}, {"row": {"f": 0.1}})
    with pytest.raises(ExprError):
        evaluate({"nope": 1}, {})
    with pytest.raises(ExprError):
        evaluate("$missing", {})
    with pytest.raises(ExprError):
        evaluate({"div": [1, 0]}, {})


def test_static_check():
    assert check_syntax({"eq": ["$row.a", "$other.b"]}, {"row"}) == ["undeclared variable $other.b"]
    assert check_syntax({"all": {"over": "$row.l", "as": "x", "test": "$x.v"}}, {"row"}) == []
    assert "unknown operator" in check_syntax({"zzz": 1}, set())[0]
