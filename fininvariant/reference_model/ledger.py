"""Double-entry ledger reference.

A posting is a list of entries ``{account, amount, currency}`` with signed
amounts (debit positive, credit negative). A posting is balanced when, for
every currency, its entries sum to zero. Posted entries are append-only:
corrections are made by reversing postings, never by editing.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any


def is_balanced(entries: Iterable[dict[str, Any]]) -> bool:
    per: dict[str, int] = defaultdict(int)
    for e in entries:
        per[str(e["currency"])] += int(e["amount"])
    return all(v == 0 for v in per.values())


def balances(entries: Iterable[dict[str, Any]]) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = defaultdict(int)
    for e in entries:
        out[(str(e["account"]), str(e["currency"]))] += int(e["amount"])
    return dict(out)


def reverse(entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**e, "amount": -int(e["amount"])} for e in entries]
