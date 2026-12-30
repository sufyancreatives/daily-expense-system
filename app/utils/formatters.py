"""Formatting helpers for money, dates and labels.

All money arithmetic goes through :class:`decimal.Decimal` so totals never
accumulate binary floating point noise.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.config import CURRENCY_SYMBOL

CENT = Decimal("0.01")


def to_decimal(value) -> Decimal:
    """Convert a number/string to a 2-place Decimal without float artefacts."""
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, bool) or value is None:
        dec = Decimal("0")
    elif isinstance(value, float):
        dec = Decimal(str(value))
    else:
        dec = Decimal(str(value).strip())
    return dec.quantize(CENT, rounding=ROUND_HALF_UP)


def money_dec(value) -> Decimal:
    """Decimal conversion that tolerates bad storage values by treating them as 0."""
    try:
        return to_decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")


def parse_money(text) -> Decimal:
    """Parse user-entered money such as ``1,250.50`` or ``Rs. 900``.

    Raises ValueError for anything that is not a finite number.
    """
    if isinstance(text, (int, float, Decimal)) and not isinstance(text, bool):
        raw = str(text)
    else:
        raw = str(text or "").strip()
        for token in ("Rs.", "Rs", "PKR", "pkr", ",", " ", "\u00a0"):
            raw = raw.replace(token, "")
        raw = raw.replace("\u2212", "-")
    if not raw:
        raise ValueError("Enter an amount.")
    try:
        dec = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("Enter a valid number.") from exc
    if not dec.is_finite():
        raise ValueError("Enter a valid number.")
    if dec.as_tuple().exponent < -2 and dec != dec.quantize(CENT, rounding=ROUND_HALF_UP):
        raise ValueError("Enter an amount with at most two decimal places.")
    return dec.quantize(CENT, rounding=ROUND_HALF_UP)


def _trim_number(dec: Decimal) -> str:
    """Group digits with commas and drop ``.00`` for whole amounts."""
    dec = dec.quantize(CENT, rounding=ROUND_HALF_UP)
    negative = dec < 0
    dec = abs(dec)
    if dec == dec.to_integral_value():
        text = f"{int(dec):,}"
    else:
        text = f"{dec:,.2f}"
    return f"-{text}" if negative else text


def format_money(value, symbol: str = CURRENCY_SYMBOL, signed: bool = False) -> str:
    """Return e.g. ``Rs. 12,500`` or ``Rs. 1,250.50``; negatives become ``-Rs. 500``."""
    try:
        dec = to_decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        dec = Decimal("0.00")
    prefix = ""
    if dec > 0 and signed:
        prefix = "+"
    if dec < 0:
        return f"-{symbol} {_trim_number(-dec)}"
    return f"{prefix}{symbol} {_trim_number(dec)}"


def format_number(value) -> str:
    """Plain grouped number used inside spreadsheets and PDF tables."""
    try:
        dec = to_decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        return str(value)
    if dec == dec.to_integral_value():
        return f"{int(dec):,}"
    return f"{dec:,.2f}"


def format_percent(part, whole) -> str:
    whole_dec = money_dec(whole)
    if whole_dec == 0:
        return "0%"
    pct = (money_dec(part) / whole_dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{int(pct)}%"


def format_date(value) -> str:
    """Format an ISO date as ``23 Dec 2026``; returns ``-`` for empty values."""
    if not value:
        return "-"
    if isinstance(value, (date, datetime)):
        d = value
    else:
        try:
            d = date.fromisoformat(str(value)[:10])
        except ValueError:
            return str(value)
    return f"{d.day:02d} {d.strftime('%b')} {d.year}"


def format_datetime(value) -> str:
    if not value:
        return "-"
    text = str(value).replace("T", " ")
    return text[:16]


def format_timestamp(value) -> str:
    """Compact timestamp used in generated file names."""
    if isinstance(value, datetime):
        return value.strftime("%Y%m%d-%H%M%S")
    return datetime.now().strftime("%Y%m%d-%H%M%S")
