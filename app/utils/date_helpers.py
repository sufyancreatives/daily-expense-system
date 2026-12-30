"""Date and period helpers.

A :class:`Period` describes the date window selected in the top bar. Monthly
views use the first/last calendar day of the month; custom ranges use the
dates picked by the user.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta

ISO = "%Y-%m-%d"


def today() -> date:
    return date.today()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today_iso() -> str:
    return date.today().isoformat()


def month_of(value) -> str:
    """Return ``YYYY-MM`` for a date or ISO date string."""
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m")
    return str(value)[:7]


def current_month() -> str:
    return date.today().strftime("%Y-%m")


def month_start(month_key: str) -> str:
    return f"{month_key}-01"


def month_end(month_key: str) -> str:
    year, month = (int(p) for p in month_key.split("-"))
    last_day = calendar.monthrange(year, month)[1]
    return f"{month_key}-{last_day:02d}"


def parse_month(month_key: str) -> tuple[int, int]:
    year_s, month_s = month_key.split("-")
    year, month = int(year_s), int(month_s)
    if not (1 <= month <= 12) or not (1900 <= year <= 2200):
        raise ValueError(f"Invalid month: {month_key!r}")
    return year, month


def add_months(month_key: str, delta: int) -> str:
    year, month = parse_month(month_key)
    index = year * 12 + (month - 1) + delta
    new_year, new_month0 = divmod(index, 12)
    return f"{new_year:04d}-{new_month0 + 1:02d}"


def month_label(month_key: str) -> str:
    """``2026-12`` -> ``December 2026``."""
    try:
        year, month = parse_month(month_key)
    except ValueError:
        return str(month_key)
    return f"{calendar.month_name[month]} {year}"


def month_short(month_key: str) -> str:
    """``2026-12`` -> ``Dec 2026``."""
    try:
        year, month = parse_month(month_key)
    except ValueError:
        return str(month_key)
    return f"{calendar.month_abbr[month]} {year}"


def month_abbr(month_key: str) -> str:
    """``2026-12`` -> ``Dec``."""
    try:
        _, month = parse_month(month_key)
    except ValueError:
        return str(month_key)
    return calendar.month_abbr[month]


def month_due_date(month_key: str, due_day: int) -> str:
    """Clamp a template due day to the real length of the month."""
    year, month = parse_month(month_key)
    last_day = calendar.monthrange(year, month)[1]
    day = max(1, min(int(due_day), last_day))
    return f"{year:04d}-{month:02d}-{day:02d}"


def iso_to_date(value: str) -> date:
    return date.fromisoformat(str(value)[:10])


@dataclass(frozen=True)
class Period:
    """Inclusive date window used by dashboard, pages and reports."""

    start: str
    end: str
    label: str
    month: str | None = None

    @classmethod
    def for_month(cls, month_key: str) -> "Period":
        return cls(
            start=month_start(month_key),
            end=month_end(month_key),
            label=month_label(month_key),
            month=month_key,
        )

    @classmethod
    def for_range(cls, start: str, end: str) -> "Period":
        if start > end:
            start, end = end, start
        same_month = month_of(start) == month_of(end)
        label = month_label(month_of(start)) if same_month else f"{start} to {end}"
        return cls(start=start, end=end, label=label, month=month_of(start) if same_month else None)

    def contains(self, iso_date: str) -> bool:
        return bool(iso_date) and self.start <= str(iso_date)[:10] <= self.end

    def months_back(self, count: int) -> list[str]:
        """List of ``count`` month keys ending at this period's month."""
        anchor = self.month or month_of(self.end)
        return [add_months(anchor, -offset) for offset in range(count - 1, -1, -1)]


def recent_months(count: int, end_month: str | None = None) -> list[str]:
    anchor = end_month or current_month()
    return [add_months(anchor, -offset) for offset in range(count - 1, -1, -1)]


def month_choices(earliest: str | None = None, latest_offset: int = 12) -> list[str]:
    """Months for selectors, newest first, covering data and next year."""
    now = current_month()
    start = earliest if earliest and earliest < now else now
    start = add_months(start, -1) if start == now else start
    start = min(start, add_months(now, -1))
    end = add_months(now, latest_offset)
    months = []
    cursor = end
    while cursor >= start:
        months.append(cursor)
        cursor = add_months(cursor, -1)
    if now not in months:
        months.append(now)
        months.sort(reverse=True)
    return months


def days_between(iso_a: str, iso_b: str) -> int:
    return (date.fromisoformat(iso_b) - date.fromisoformat(iso_a)).days


def add_days(iso_value: str, days: int) -> str:
    return (date.fromisoformat(iso_value) + timedelta(days=days)).isoformat()
