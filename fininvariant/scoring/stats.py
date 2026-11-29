"""Statistics used by the pre-registered protocol (docs/research_protocol.md).

Pure Python, deterministic given a seed. No result in the paper is computed
outside this module and experiments/scripts/.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from discordant counts b and c."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def wilson(successes: int, n: int, z: float = 1.959963984540054) -> list[float]:
    """Wilson score 95% interval for a proportion, rounded to 4 places."""
    if n == 0:
        return [0.0, 1.0]
    p = successes / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni adjusted p-values."""
    order = sorted(pvalues, key=lambda k: pvalues[k])
    m = len(order)
    adj: dict[str, float] = {}
    running = 0.0
    for i, k in enumerate(order):
        running = max(running, min(1.0, (m - i) * pvalues[k]))
        adj[k] = running
    return adj


def bootstrap_ci(
    values: Sequence[float],
    stat: Callable[[Sequence[float]], float] | None = None,
    n_resamples: int = 10_000,
    seed: int = 0,
    alpha: float = 0.05,
) -> list[float]:
    """Percentile bootstrap CI; ``values`` are per-cluster (per-task) statistics."""
    if not values:
        return [math.nan, math.nan]
    f = stat or (lambda xs: sum(xs) / len(xs))
    rng = random.Random(seed)
    n = len(values)
    reps = sorted(f([values[rng.randrange(n)] for _ in range(n)]) for _ in range(n_resamples))
    lo = reps[int(alpha / 2 * n_resamples)]
    hi = reps[min(n_resamples - 1, int((1 - alpha / 2) * n_resamples))]
    return [lo, hi]


def wilcoxon_signed_rank(diffs: Sequence[float]) -> dict[str, float]:
    """Two-sided Wilcoxon signed-rank test (zeros dropped, average ranks for
    ties). Exact enumeration for n <= 20, normal approximation otherwise.
    Returns W+, n, p and the matched-pairs rank-biserial correlation."""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return {"w_plus": 0.0, "n": 0, "p": 1.0, "rank_biserial": 0.0}
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    w_plus = sum(r for r, x in zip(ranks, d, strict=True) if x > 0)
    total = n * (n + 1) / 2
    w_minus = total - w_plus
    if n <= 20:
        # Exact null distribution of W+ over all sign assignments (integer ranks
        # assumed; with ties this is an approximation, stated in the paper).
        counts = {0: 1}
        for r in range(1, n + 1):
            nxt: dict[int, int] = {}
            for s, c in counts.items():
                nxt[s] = nxt.get(s, 0) + c
                nxt[s + r] = nxt.get(s + r, 0) + c
            counts = nxt
        w = min(w_plus, w_minus)
        tail = sum(c for s, c in counts.items() if s <= w) / 2**n
        p = min(1.0, 2 * tail)
    else:
        mu = total / 2
        sigma = math.sqrt(n * (n + 1) * (2 * n + 1) / 24)
        z = (abs(w_plus - mu) - 0.5) / sigma
        p = math.erfc(z / math.sqrt(2))
    return {"w_plus": w_plus, "n": n, "p": p, "rank_biserial": (w_plus - w_minus) / total}


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased pass@k (Chen et al. 2021): 1 - C(n-c, k) / C(n, k)."""
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float:
    """pass^k (tau-bench): probability that k trials drawn without replacement
    from n all succeed, C(c, k) / C(n, k)."""
    if k > n:
        raise ValueError("k > n")
    return math.comb(c, k) / math.comb(n, k)
