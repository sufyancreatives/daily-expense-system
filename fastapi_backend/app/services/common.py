"""Shared helpers: money serialization, month math, timezone, password policy."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from fastapi import HTTPException

TWO_PLACES = Decimal("0.01")
ZERO = Decimal("0.00")
MAX_MONEY = Decimal("9999999999.99")  # DECIMAL(12,2)

ALLOWED_TIMEZONES = [
    "Asia/Karachi",
    "Asia/Dubai",
    "Asia/Kolkata",
    "Asia/Riyadh",
    "Asia/Singapore",
    "UTC",
    "Europe/London",
    "Europe/Berlin",
    "America/New_York",
    "America/Chicago",
    "America/Los_Angeles",
    "Australia/Sydney",
]

ALLOWED_CURRENCIES = ["PKR", "USD", "EUR", "GBP", "AED", "SAR", "CAD", "AUD", "INR"]
THEMES = ["light", "dark", "system"]
DATE_FORMATS = ["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"]


def D(value) -> Decimal:
    """Convert any numeric/string value to a 2dp Decimal safely."""
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    try:
        return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise HTTPException(status_code=400, detail="Invalid monetary amount.")


def money(value) -> str:
    """Serialize money as a 2-decimal string (never float)."""
    return f"{D(value):.2f}"


def iso(dt: datetime | date | None) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.isoformat()


def month_bounds(month: str) -> tuple[date, date]:
    """Return (first day, first day of next month) for a YYYY-MM string."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month or ""):
        raise HTTPException(status_code=400, detail="Month must be in YYYY-MM format.")
    y, m = int(month[:4]), int(month[5:7])
    start = date(y, m, 1)
    if m == 12:
        nxt = date(y + 1, 1, 1)
    else:
        nxt = date(y, m + 1, 1)
    return start, nxt


def month_end(month: str) -> date:
    start, nxt = month_bounds(month)
    return date.fromordinal(nxt.toordinal() - 1)


def add_months(month: str, delta: int) -> str:
    y, m = int(month[:4]), int(month[5:7])
    total = y * 12 + (m - 1) + delta
    ny, nm = divmod(total, 12)
    return f"{ny:04d}-{nm + 1:02d}"


def local_now(tz_name: str | None = None) -> datetime:
    try:
        tz = ZoneInfo(tz_name or "Asia/Karachi")
    except Exception:
        tz = ZoneInfo("UTC")
    return datetime.now(timezone.utc).astimezone(tz)


def local_today(tz_name: str | None = None) -> date:
    return local_now(tz_name).date()


def current_month(tz_name: str | None = None) -> str:
    today = local_today(tz_name)
    return f"{today.year:04d}-{today.month:02d}"


def current_year(tz_name: str | None = None) -> int:
    return local_today(tz_name).year


def month_label(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{calendar.month_name[m]} {y}"


def last_months(month: str, count: int = 6) -> list[str]:
    return [add_months(month, -i) for i in range(count - 1, -1, -1)]


def clamp_due_day(month: str, due_day: int) -> date:
    y, m = int(month[:4]), int(month[5:7])
    last_day = calendar.monthrange(y, m)[1]
    return date(y, m, max(1, min(int(due_day or 1), last_day)))


def normalize_name(value: str, field: str = "Name") -> str:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        raise HTTPException(status_code=400, detail=f"{field} is required.")
    return cleaned


def normalize_email(value: str) -> str:
    return str(value or "").strip().lower()


def validate_money(value, field: str = "Amount", allow_zero: bool = False) -> Decimal:
    amount = D(value)
    if allow_zero:
        if amount < ZERO:
            raise HTTPException(status_code=400, detail=f"{field} cannot be negative.")
    elif amount <= ZERO:
        raise HTTPException(status_code=400, detail=f"{field} must be greater than 0.")
    if amount > MAX_MONEY:
        raise HTTPException(status_code=400, detail=f"{field} is too large.")
    return amount


def validate_password_policy(
    password: str,
    policy: dict,
    email: str | None = None,
) -> str:
    """Validate a password against the platform password policy."""
    pwd = "" if password is None else str(password)
    min_len = int(policy.get("password_min_length", 8) or 8)
    if len(pwd) < min_len:
        raise HTTPException(status_code=400, detail=f"Password must be at least {min_len} characters long.")
    if len(pwd) > 256:
        raise HTTPException(status_code=400, detail="Password is too long (maximum 256 characters).")
    if pwd.strip() != pwd:
        raise HTTPException(status_code=400, detail="Password cannot start or end with spaces.")

    missing: list[str] = []
    if policy.get("password_require_lower", True) and not any(c.islower() for c in pwd):
        missing.append("a lowercase letter")
    if policy.get("password_require_upper", True) and not any(c.isupper() for c in pwd):
        missing.append("an uppercase letter")
    if policy.get("password_require_digit", True) and not any(c.isdigit() for c in pwd):
        missing.append("a number")
    if policy.get("password_require_symbol", True) and not any(not c.isalnum() for c in pwd):
        missing.append("a symbol")
    if missing:
        raise HTTPException(
            status_code=400,
            detail="Password must include " + ", ".join(missing) + ".",
        )
    if email:
        local = email.split("@")[0].strip().lower()
        if len(local) >= 3 and local in pwd.lower():
            raise HTTPException(status_code=400, detail="Password must not contain your email address.")
    return pwd
