"""Reference values here are computed by hand (see comments), not by the code
under test."""

import math

import pytest

from fininvariant.generators.scenarios import generate
from fininvariant.scoring.stats import (
    bootstrap_ci,
    holm,
    mcnemar_exact,
    pass_at_k,
    pass_hat_k,
    wilcoxon_signed_rank,
    wilson,
)


def test_mcnemar_exact() -> None:
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(0, 5) == pytest.approx(2 / 32)  # 2 * C(5,0) / 2^5
    assert mcnemar_exact(5, 0) == mcnemar_exact(0, 5)
    assert mcnemar_exact(3, 3) == 1.0  # capped at 1
    assert mcnemar_exact(1, 9) == pytest.approx(2 * 11 / 1024)  # 2 * (1 + 10) / 2^10


def test_wilson() -> None:
    assert wilson(0, 0) == [0.0, 1.0]
    assert wilson(0, 10) == [0.0, 0.2775]  # textbook value
    lo, hi = wilson(5, 10)
    assert lo == pytest.approx(1 - hi, abs=1e-4)  # symmetric at p = 0.5
    assert wilson(10, 10)[1] == 1.0


def test_holm() -> None:
    adj = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adj["a"] == pytest.approx(0.03)  # 3 * 0.01
    assert adj["c"] == pytest.approx(0.06)  # 2 * 0.03
    assert adj["b"] == pytest.approx(0.06)  # max(0.06, 1 * 0.04): monotone
    assert holm({"x": 0.9, "y": 0.8})["x"] == 1.0


def test_bootstrap_ci() -> None:
    assert bootstrap_ci([0.4] * 7) == [pytest.approx(0.4), pytest.approx(0.4)]
    lo, hi = bootstrap_ci([0.0, 1.0] * 10, n_resamples=2000, seed=1)
    assert lo < 0.5 < hi
    assert bootstrap_ci([0.0, 1.0] * 10, n_resamples=2000, seed=1) == [lo, hi]  # deterministic
    assert all(math.isnan(x) for x in bootstrap_ci([]))


def test_wilcoxon_signed_rank() -> None:
    r = wilcoxon_signed_rank([1, 2, 3, 4, 5])
    assert r["w_plus"] == 15 and r["n"] == 5
    assert r["p"] == pytest.approx(2 / 32)  # only the all-positive assignment is as extreme
    assert r["rank_biserial"] == 1.0
    assert wilcoxon_signed_rank([0, 0])["p"] == 1.0
    r = wilcoxon_signed_rank([1, -1, 2, -2])  # perfectly balanced
    assert r["rank_biserial"] == 0.0 and r["p"] == 1.0
    big = wilcoxon_signed_rank(list(range(1, 31)))  # normal approximation branch
    assert big["n"] == 30 and big["p"] < 1e-5


def test_pass_at_k_and_pass_hat_k() -> None:
    assert pass_at_k(10, 3, 1) == pytest.approx(0.3)
    assert pass_at_k(10, 0, 5) == 0.0
    assert pass_at_k(5, 3, 3) == 1.0  # n - c < k
    assert pass_at_k(10, 3, 2) == pytest.approx(1 - 21 / 45)  # 1 - C(7,2)/C(10,2)
    assert pass_hat_k(10, 3, 2) == pytest.approx(3 / 45)  # C(3,2)/C(10,2)
    assert pass_hat_k(4, 4, 4) == 1.0
    with pytest.raises(ValueError):
        pass_hat_k(3, 3, 4)


def test_invoicing_generator_is_deterministic_and_well_formed() -> None:
    for seed in range(25):
        s = generate("invoicing", seed)
        assert s == generate("invoicing", seed)
        assert s["faults"] == []
        ops = [st["op"] for st in s["steps"]]
        assert ops[0] == "create_customer"
        assert "create_invoice" in ops
        times = [st["at"] for st in s["steps"]]
        assert times == sorted(times)
        for st in s["steps"]:
            for line in st["args"].get("lines", []):
                assert isinstance(line["unit_price"], str)  # decimal strings, never floats
