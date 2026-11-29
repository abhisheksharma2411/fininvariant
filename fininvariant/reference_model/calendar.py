"""Billing-calendar reference: monthly periods anchored to a day of month.

Times are Unix seconds in UTC. Billing periods are computed in UTC, so
daylight-saving transitions cannot shift a period boundary; tasks that render
local times must convert at the edge. A monthly period anchored on day 31
clamps to the last day of shorter months and returns to 31 when possible
(Jan 31 -> Feb 28/29 -> Mar 31), which is the policy the benchmark declares.
"""

from __future__ import annotations

import calendar
from datetime import UTC, datetime


def _dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC)


def add_months(ts: int, months: int, anchor_day: int) -> int:
    """Advance ``ts`` by ``months`` keeping the time of day, clamped to month end."""
    d = _dt(ts)
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    day = min(anchor_day, calendar.monthrange(year, month)[1])
    return int(d.replace(year=year, month=month, day=day).timestamp())


def period_end(start: int, anchor_day: int, interval_months: int = 1) -> int:
    return add_months(start, interval_months, anchor_day)


def anchor_of(ts: int) -> int:
    return _dt(ts).day


def is_leap(year: int) -> bool:
    return calendar.isleap(year)
