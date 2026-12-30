"""Input validation helpers.

Validators either return clean, normalised values or raise
:class:`~app.errors.ValidationError` with a message that is safe to show to
the user.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from app.errors import ValidationError
from app.utils.formatters import parse_money, to_decimal

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
CONTACT_RE = re.compile(r"^[0-9+\-() ]{3,30}$")
MAX_AMOUNT = Decimal("999999999999.99")


def normalize_username(value) -> str:
    return str(value or "").strip().lower()


def validate_username(value) -> str:
    username = normalize_username(value)
    if not username:
        raise ValidationError("Username is required.")
    if not USERNAME_RE.match(username):
        raise ValidationError(
            "Username must be 3-32 characters and may contain lowercase letters, "
            "numbers, dots, underscores and hyphens (starting with a letter or number)."
        )
    return username


def validate_password(password, username: str | None = None, min_length: int = 10) -> str:
    """Enforce a strong password or long passphrase."""
    pwd = "" if password is None else str(password)
    min_len = max(8, int(min_length or 10))
    if len(pwd) < min_len:
        raise ValidationError(
            f"Password must be at least {min_len} characters long. "
            "A long passphrase works well."
        )
    if pwd.strip() != pwd or not pwd:
        raise ValidationError("Password cannot be only spaces or start/end with spaces.")
    if len(pwd) > 256:
        raise ValidationError("Password is too long (maximum 256 characters).")
    classes = sum(
        [
            any(c.islower() for c in pwd),
            any(c.isupper() for c in pwd),
            any(c.isdigit() for c in pwd),
            any(not c.isalnum() for c in pwd),
        ]
    )
    # Either mix character types, or use a long passphrase (16+ characters).
    if classes < 2 and len(pwd) < 16:
        raise ValidationError(
            "Password is too weak. Mix upper/lower case, numbers or symbols, "
            "or use a passphrase of at least 16 characters."
        )
    if username:
        uname = normalize_username(username)
        if len(uname) >= 3 and uname in pwd.lower():
            raise ValidationError("Password must not contain the username.")
    return pwd


def validate_amount(value, field: str = "Amount", allow_zero: bool = False) -> Decimal:
    try:
        dec = parse_money(value)
    except ValueError as exc:
        raise ValidationError(f"{field}: {exc}") from exc
    if allow_zero and dec < 0:
        raise ValidationError(f"{field} cannot be negative.")
    if not allow_zero and dec <= 0:
        raise ValidationError(f"{field} must be greater than zero.")
    if dec > MAX_AMOUNT:
        raise ValidationError(f"{field} is too large.")
    return to_decimal(dec)


def validate_date(value, field: str = "Date", allow_empty: bool = False) -> str | None:
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()
    if not text:
        if allow_empty:
            return None
        raise ValidationError(f"{field} is required.")
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"{field} must be a valid date (YYYY-MM-DD).") from exc
    if not (1900 <= parsed.year <= 2200):
        raise ValidationError(f"{field} is outside the supported range.")
    return parsed.isoformat()


def validate_month(value, field: str = "Month") -> str:
    text = str(value or "").strip()
    if not re.match(r"^\d{4}-\d{2}$", text):
        raise ValidationError(f"{field} must use the YYYY-MM format.")
    year, month = int(text[:4]), int(text[5:])
    if not (1900 <= year <= 2200) or not (1 <= month <= 12):
        raise ValidationError(f"{field} is not a valid month.")
    return text


def validate_required_text(value, field: str = "Field", min_len: int = 1, max_len: int = 200) -> str:
    text = str(value or "").strip()
    if len(text) < min_len:
        if min_len <= 1:
            raise ValidationError(f"{field} is required.")
        raise ValidationError(f"{field} must be at least {min_len} characters.")
    if len(text) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters.")
    return text


def validate_optional_text(value, field: str = "Field", max_len: int = 500) -> str:
    text = str(value or "").strip()
    if len(text) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters.")
    return text


def validate_contact(value) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if not CONTACT_RE.match(text):
        raise ValidationError("Contact number may contain digits, spaces and + - ( ) only (3-30 characters).")
    return text


def validate_choice(value, choices, field: str = "Value") -> str:
    text = str(value or "").strip()
    if text not in choices:
        raise ValidationError(f"{field} must be one of: {', '.join(choices)}.")
    return text
