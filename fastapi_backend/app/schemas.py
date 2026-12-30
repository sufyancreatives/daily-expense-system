"""Pydantic request schemas (input validation). Responses are plain dicts with string money."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator
from pydantic import constr

MonthStr = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
NonNegativeMoney = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


def _clean_text(value):
    if isinstance(value, str):
        return " ".join(value.split())
    return value


# ---------------------------------------------------------------------------
# Auth / registration / profile
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)
    accept_terms: bool

    @field_validator("full_name", mode="before")
    @classmethod
    def _name(cls, v):
        return _clean_text(v)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    remember_me: bool = False


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class VerifyTokenRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


class ChangeEmailRequest(BaseModel):
    new_email: EmailStr
    current_password: str = Field(min_length=1, max_length=256)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class UpdateProfileRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)

    @field_validator("full_name", mode="before")
    @classmethod
    def _name(cls, v):
        return _clean_text(v)


class AdminLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


# ---------------------------------------------------------------------------
# User settings
# ---------------------------------------------------------------------------
class UserSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    currency: Optional[str] = None
    timezone: Optional[str] = None
    theme: Optional[Literal["light", "dark", "system"]] = None
    date_format: Optional[Literal["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"]] = None
    opening_balance: Optional[NonNegativeMoney] = None
    notify_security: Optional[bool] = None
    notify_monthly_summary: Optional[bool] = None
    support_access_consent: Optional[bool] = None

    @field_validator("opening_balance", mode="before")
    @classmethod
    def _blank_opening(cls, v):
        if v is None or (isinstance(v, str) and v.strip() == ""):
            return None
        return v

    @field_validator("household_name", mode="before")
    @classmethod
    def _household(cls, v):
        if v is None:
            return v
        cleaned = _clean_text(v)
        if not cleaned:
            raise ValueError("Household name is required.")
        return cleaned


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------
class IncomeCategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, v):
        return _clean_text(v)


class IncomeCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    is_active: Optional[bool] = None

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, v):
        if v is None:
            return v
        return _clean_text(v)


class ExpenseCategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    expense_type: Literal["fixed", "daily"]

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, v):
        return _clean_text(v)


class ExpenseCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    expense_type: Optional[Literal["fixed", "daily"]] = None
    is_active: Optional[bool] = None

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, v):
        if v is None:
            return v
        return _clean_text(v)


# ---------------------------------------------------------------------------
# Income
# ---------------------------------------------------------------------------
class IncomePayload(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    amount: PositiveMoney
    received_date: date
    income_type: Literal["regular", "extra"]
    category_id: int = Field(gt=0)
    description: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return _clean_text(v)


# ---------------------------------------------------------------------------
# Recurring templates / fixed bills / payments
# ---------------------------------------------------------------------------
class TemplatePayload(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category_id: int = Field(gt=0)
    expected_amount: PositiveMoney
    due_day: int = Field(ge=1, le=31)
    is_active: bool = True

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return _clean_text(v)


class GenerateExpensesRequest(BaseModel):
    month: MonthStr
    template_id: Optional[int] = Field(default=None, gt=0)


class FixedBillPayload(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category_id: int = Field(gt=0)
    amount: PositiveMoney
    billing_month: MonthStr
    due_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return _clean_text(v)


class PaymentPayload(BaseModel):
    amount: PositiveMoney
    payment_date: date
    notes: Optional[str] = Field(default=None, max_length=500)


class MarkPaidPayload(BaseModel):
    payment_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# Daily expenses
# ---------------------------------------------------------------------------
class DailyExpensePayload(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    amount: PositiveMoney
    expense_date: date
    category_id: int = Field(gt=0)
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return _clean_text(v)


# ---------------------------------------------------------------------------
# Loans (udhar / lending)
# ---------------------------------------------------------------------------
class LoanPayload(BaseModel):
    loan_type: Literal["borrowed", "lent"]
    person_name: str = Field(min_length=1, max_length=120)
    contact_number: Optional[str] = Field(default=None, max_length=40)
    original_amount: PositiveMoney
    loan_date: date
    expected_return_date: Optional[date] = None
    description: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("person_name", mode="before")
    @classmethod
    def _person(cls, v):
        return _clean_text(v)

    @field_validator("contact_number", "description", mode="before")
    @classmethod
    def _blank(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.expected_return_date and self.expected_return_date < self.loan_date:
            raise ValueError("Expected return date cannot be before the loan date.")
        return self


class LoanUpdatePayload(BaseModel):
    person_name: str = Field(min_length=1, max_length=120)
    contact_number: Optional[str] = Field(default=None, max_length=40)
    original_amount: PositiveMoney
    loan_date: date
    expected_return_date: Optional[date] = None
    description: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("person_name", mode="before")
    @classmethod
    def _person(cls, v):
        return _clean_text(v)

    @field_validator("contact_number", "description", mode="before")
    @classmethod
    def _blank(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.expected_return_date and self.expected_return_date < self.loan_date:
            raise ValueError("Expected return date cannot be before the loan date.")
        return self


class LoanTransactionPayload(BaseModel):
    amount: PositiveMoney
    transaction_date: date
    notes: Optional[str] = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# Super Admin
# ---------------------------------------------------------------------------
class PlatformSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform_name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    platform_logo_url: Optional[str] = Field(default=None, max_length=500)
    registration_enabled: Optional[bool] = None
    require_email_verification: Optional[bool] = None
    maintenance_mode: Optional[bool] = None
    announcement: Optional[str] = Field(default=None, max_length=1000)
    password_min_length: Optional[int] = Field(default=None, ge=8, le=64)
    password_require_upper: Optional[bool] = None
    password_require_lower: Optional[bool] = None
    password_require_digit: Optional[bool] = None
    password_require_symbol: Optional[bool] = None
    session_idle_minutes: Optional[int] = Field(default=None, ge=5, le=1440)
    session_absolute_hours: Optional[int] = Field(default=None, ge=1, le=168)
    remember_me_days: Optional[int] = Field(default=None, ge=1, le=90)
    remember_me_idle_days: Optional[int] = Field(default=None, ge=1, le=30)
    max_failed_logins: Optional[int] = Field(default=None, ge=3, le=20)
    lockout_minutes: Optional[int] = Field(default=None, ge=1, le=120)
    support_access_enabled: Optional[bool] = None

    @field_validator("platform_name", mode="before")
    @classmethod
    def _pname(cls, v):
        if v is None:
            return v
        cleaned = _clean_text(v)
        if not cleaned:
            raise ValueError("Platform name is required.")
        return cleaned

    @field_validator("platform_logo_url", mode="before")
    @classmethod
    def _logo(cls, v):
        if v is None:
            return v
        v = str(v).strip()
        if v and not (v.startswith("https://") or v.startswith("http://") or v.startswith("/")):
            raise ValueError("Logo URL must start with https://, http:// or /.")
        return v

    @field_validator("announcement", mode="before")
    @classmethod
    def _ann(cls, v):
        if v is None:
            return v
        return str(v).strip()

    @model_validator(mode="after")
    def _remember_idle(self):
        if self.remember_me_days is not None and self.remember_me_idle_days is not None:
            if self.remember_me_idle_days > self.remember_me_days:
                raise ValueError("Remember-me idle days cannot exceed the remember-me session length.")
        return self


class AdminUserActionRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v


class AdminDeleteUserRequest(BaseModel):
    confirm_email: EmailStr
    reason: Optional[str] = Field(default=None, max_length=500)


class SupportAccessCreateRequest(BaseModel):
    user_id: int = Field(gt=0)
    reason: str = Field(min_length=10, max_length=500)
    duration_minutes: int = Field(ge=5, le=60)

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, v):
        return _clean_text(v)


class AdminBackupRestoreRequest(BaseModel):
    filename: str = Field(min_length=5, max_length=200)


class UserBackupRestoreRequest(BaseModel):
    filename: str = Field(min_length=5, max_length=200)
