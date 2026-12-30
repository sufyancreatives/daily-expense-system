"""Encrypted backups.

- Platform backups (Super Admin): full platform + tenant data, Fernet-encrypted
  (.hfbak). Restoring wipes all data and sessions, so everyone must sign in again.
- User workspace backups: export/restore only the authenticated user's own
  financial workspace (categories, templates, income, expenses, payments, loans,
  loan transactions, settings). Restoring remaps IDs and never touches other users.

Backup keys are derived from SECRET_KEY (PBKDF2-HMAC-SHA256). Keep SECRET_KEY
stable and safe; without it existing backups cannot be decrypted.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Integer, JSON, Numeric, Text, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base
from app.core.security import decrypt_bytes, encrypt_bytes
from app.models import (
    Expense,
    ExpenseCategory,
    ExpensePayment,
    Income,
    IncomeCategory,
    Loan,
    LoanTransaction,
    RecurringExpenseTemplate,
    UserSetting,
)
from app.services.settings_store import USER_DEFAULTS

BACKUP_FORMAT = "homeflow-backup"
BACKUP_VERSION = 2

# Parent-first order for inserts.
PLATFORM_BACKUP_TABLES = [
    "platform_admins",
    "platform_settings",
    "users",
    "income_categories",
    "expense_categories",
    "recurring_expense_templates",
    "income",
    "expenses",
    "expense_payments",
    "loans",
    "loan_transactions",
    "user_settings",
    "audit_logs",
    "user_notifications",
    "support_access_grants",
    "platform_audit_logs",
]

# Child-first order for wiping everything before a restore.
PLATFORM_WIPE_TABLES = [
    "user_sessions",
    "platform_admin_sessions",
    "email_verification_tokens",
    "password_reset_tokens",
    "loan_transactions",
    "expense_payments",
    "expenses",
    "income",
    "recurring_expense_templates",
    "loans",
    "income_categories",
    "expense_categories",
    "user_settings",
    "user_notifications",
    "support_access_grants",
    "audit_logs",
    "platform_audit_logs",
    "users",
    "platform_settings",
    "platform_admins",
]

USER_BACKUP_TABLES = [
    "income_categories",
    "expense_categories",
    "recurring_expense_templates",
    "income",
    "expenses",
    "expense_payments",
    "loans",
    "loan_transactions",
    "user_settings",
]

_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]+\.hfbak$")


class BackupError(Exception):
    pass


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------
def _serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _serialize_row(mapping) -> dict:
    return {key: _serialize_value(mapping[key]) for key in mapping.keys()}


def _coerce(col, value: Any) -> Any:
    if value is None:
        return None
    col_type = col.type
    if isinstance(col_type, DateTime):
        if isinstance(value, datetime):
            return value.replace(tzinfo=None)
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            raise BackupError("Backup contains an invalid date/time value.")
        return parsed.replace(tzinfo=None)
    if isinstance(col_type, Date):
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            raise BackupError("Backup contains an invalid date value.")
    if isinstance(col_type, Boolean):
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    if isinstance(col_type, Integer):
        try:
            return int(value)
        except (TypeError, ValueError):
            raise BackupError("Backup contains an invalid integer value.")
    if isinstance(col_type, Numeric):
        try:
            return Decimal(str(value)).quantize(Decimal("0.01"))
        except Exception:
            raise BackupError("Backup contains an invalid monetary amount.")
    if isinstance(col_type, JSON):
        if isinstance(value, str):
            try:
                return json.loads(value)
            except Exception:
                raise BackupError("Backup contains invalid JSON data.")
        return value
    if isinstance(col_type, Text):
        return str(value)
    return value


def _insert_rows(conn: Connection, table, rows: list[dict]) -> int:
    if not rows:
        return 0
    columns = {c.key: c for c in table.columns}
    payload: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            raise BackupError("Backup contains an invalid row.")
        clean = {k: _coerce(columns[k], v) for k, v in row.items() if k in columns}
        payload.append(clean)
    if payload:
        conn.execute(table.insert(), payload)
    return len(payload)


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------
def _backup_root() -> Path:
    path = Path(settings.BACKUP_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _user_dir(user_id: int) -> Path:
    path = _backup_root() / f"user_{int(user_id)}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _platform_path(filename: str) -> Path:
    name = Path(str(filename or "")).name
    if name != filename or not _SAFE_NAME.match(name):
        raise BackupError("Invalid backup file name.")
    return _backup_root() / name


def _user_path(user_id: int, filename: str) -> Path:
    name = Path(str(filename or "")).name
    if name != filename or not _SAFE_NAME.match(name):
        raise BackupError("Invalid backup file name.")
    return _user_dir(user_id) / name


def _file_meta(path: Path) -> dict:
    stat = path.stat()
    created = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).replace(tzinfo=None)
    return {
        "filename": path.name,
        "size_bytes": stat.st_size,
        "created_at": created.isoformat(),
    }


def _encrypt_payload(payload: dict) -> bytes:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return encrypt_bytes(raw)


def _decrypt_payload(blob: bytes) -> dict:
    try:
        raw = decrypt_bytes(blob)
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        raise BackupError("The backup file is unreadable, corrupted, or was encrypted with a different key.")
    if not isinstance(payload, dict) or payload.get("format") != BACKUP_FORMAT:
        raise BackupError("This file is not a valid HomeFlow backup.")
    if int(payload.get("version") or 0) != BACKUP_VERSION:
        raise BackupError("Unsupported backup version.")
    if not isinstance(payload.get("data"), dict):
        raise BackupError("The backup file is missing its data section.")
    return payload


def _new_filename(prefix: str) -> str:
    now = datetime.now(timezone.utc)
    return f"{prefix}-{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.hfbak"


# ---------------------------------------------------------------------------
# Platform backups
# ---------------------------------------------------------------------------
def list_platform_backups() -> list[dict]:
    root = _backup_root()
    files = sorted(root.glob("*.hfbak"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [_file_meta(p) for p in files]


def create_platform_backup(db: Session) -> dict:
    data: dict[str, list[dict]] = {}
    for name in PLATFORM_BACKUP_TABLES:
        table = Base.metadata.tables[name]
        rows = db.execute(select(table)).mappings().all()
        data[name] = [_serialize_row(r) for r in rows]
    payload = {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "scope": "platform",
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "data": data,
    }
    filename = _new_filename("homeflow-platform-backup")
    target = _backup_root() / filename
    target.write_bytes(_encrypt_payload(payload))
    meta = _file_meta(target)
    meta["scope"] = "platform"
    meta["counts"] = {name: len(rows) for name, rows in data.items()}
    return meta


def read_platform_backup_file(filename: str) -> bytes:
    path = _platform_path(filename)
    if not path.is_file():
        raise BackupError("Backup file not found.")
    return path.read_bytes()


def restore_platform_backup(db: Session, filename: str) -> dict:
    path = _platform_path(filename)
    if not path.is_file():
        raise BackupError("Backup file not found.")
    payload = _decrypt_payload(path.read_bytes())
    if payload.get("scope") != "platform":
        raise BackupError("This is not a platform backup file.")
    data = payload["data"]
    if not isinstance(data.get("platform_admins"), list) or not data["platform_admins"]:
        raise BackupError("The backup does not contain any platform administrator account.")
    if not isinstance(data.get("users"), list):
        raise BackupError("The backup is missing user data.")
    for name, rows in data.items():
        if name not in PLATFORM_BACKUP_TABLES:
            continue
        if not isinstance(rows, list):
            raise BackupError("The backup contains an invalid table section.")

    counts: dict[str, int] = {}
    try:
        db.rollback()
        conn = db.connection()
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        try:
            for name in PLATFORM_WIPE_TABLES:
                if name in Base.metadata.tables:
                    conn.execute(text(f"DELETE FROM `{name}`"))
            for name in PLATFORM_BACKUP_TABLES:
                rows = data.get(name) or []
                counts[name] = _insert_rows(conn, Base.metadata.tables[name], rows)
        finally:
            conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        db.commit()
    except BackupError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise BackupError("The backup content is invalid or conflicts with database constraints.")
    except Exception:
        db.rollback()
        raise BackupError("The backup could not be restored.")
    return {
        "filename": filename,
        "restored_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "counts": counts,
    }


# ---------------------------------------------------------------------------
# User workspace backups
# ---------------------------------------------------------------------------
def list_user_backups(user_id: int) -> list[dict]:
    directory = _user_dir(user_id)
    files = sorted(directory.glob("*.hfbak"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [_file_meta(p) for p in files]


def create_user_backup(db: Session, user_id: int) -> dict:
    uid = int(user_id)
    data: dict[str, list[dict]] = {}
    for name in USER_BACKUP_TABLES:
        table = Base.metadata.tables[name]
        rows = db.execute(select(table).where(table.c.user_id == uid)).mappings().all()
        data[name] = [_serialize_row(r) for r in rows]
    payload = {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "scope": "user",
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "data": data,
    }
    filename = _new_filename("homeflow-workspace-backup")
    target = _user_dir(uid) / filename
    target.write_bytes(_encrypt_payload(payload))
    meta = _file_meta(target)
    meta["scope"] = "user"
    meta["counts"] = {name: len(rows) for name, rows in data.items()}
    return meta


def read_user_backup_file(user_id: int, filename: str) -> bytes:
    path = _user_path(user_id, filename)
    if not path.is_file():
        raise BackupError("Backup file not found.")
    return path.read_bytes()


def _make_row_object(model, row: dict, overrides: dict, skip: set[str] | None = None):
    if not isinstance(row, dict):
        raise BackupError("Backup contains an invalid row.")
    skip = skip or set()
    cols = {c.key: c for c in model.__table__.columns}
    values: dict[str, Any] = {}
    for key, col in cols.items():
        if key == "id" or key in skip:
            continue
        if key in overrides:
            values[key] = overrides[key]
            continue
        if key in row:
            values[key] = _coerce(col, row[key])
    values.update({k: v for k, v in overrides.items() if k not in values})
    return model(**values)


def _expand_user_backup(payload: dict) -> tuple[dict[str, list[dict]], dict[str, Any]]:
    if payload.get("scope") != "user":
        raise BackupError("This is not a user workspace backup file.")
    data = payload["data"]
    for name in USER_BACKUP_TABLES:
        rows = data.get(name)
        if not isinstance(rows, list):
            raise BackupError("The workspace backup is missing one or more data sections.")
    created_at = payload.get("created_at") or ""
    return data, {"created_at": created_at}


def restore_user_backup(db: Session, user_id: int, filename: str) -> dict:
    uid = int(user_id)
    path = _user_path(uid, filename)
    if not path.is_file():
        raise BackupError("Backup file not found.")
    payload = _decrypt_payload(path.read_bytes())
    data, _ = _expand_user_backup(payload)
    counts: dict[str, int] = {}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        # Remove only this user's workspace records (never other tenants).
        db.query(LoanTransaction).filter(LoanTransaction.user_id == uid).delete(synchronize_session=False)
        db.query(ExpensePayment).filter(ExpensePayment.user_id == uid).delete(synchronize_session=False)
        db.query(Loan).filter(Loan.user_id == uid).delete(synchronize_session=False)
        db.query(Expense).filter(Expense.user_id == uid).delete(synchronize_session=False)
        db.query(RecurringExpenseTemplate).filter(RecurringExpenseTemplate.user_id == uid).delete(
            synchronize_session=False
        )
        db.query(Income).filter(Income.user_id == uid).delete(synchronize_session=False)
        db.query(IncomeCategory).filter(IncomeCategory.user_id == uid).delete(synchronize_session=False)
        db.query(ExpenseCategory).filter(ExpenseCategory.user_id == uid).delete(synchronize_session=False)
        db.query(UserSetting).filter(UserSetting.user_id == uid).delete(synchronize_session=False)
        db.flush()

        income_cat_map: dict[int, int] = {}
        for row in data["income_categories"]:
            obj = _make_row_object(IncomeCategory, row, {"user_id": uid})
            if not obj.name:
                raise BackupError("Backup contains an income category without a name.")
            db.add(obj)
            db.flush()
            income_cat_map[int(row.get("id"))] = obj.id
        counts["income_categories"] = len(income_cat_map)

        expense_cat_map: dict[int, int] = {}
        for row in data["expense_categories"]:
            if row.get("expense_type") not in ("fixed", "daily"):
                raise BackupError("Backup contains an invalid expense category type.")
            obj = _make_row_object(ExpenseCategory, row, {"user_id": uid})
            if not obj.name:
                raise BackupError("Backup contains an expense category without a name.")
            db.add(obj)
            db.flush()
            expense_cat_map[int(row.get("id"))] = obj.id
        counts["expense_categories"] = len(expense_cat_map)

        template_map: dict[int, int] = {}
        for row in data["recurring_expense_templates"]:
            cat_id = expense_cat_map.get(int(row.get("category_id") or 0))
            if cat_id is None:
                raise BackupError("Backup contains a recurring template with an unknown category.")
            obj = _make_row_object(
                RecurringExpenseTemplate, row, {"user_id": uid, "category_id": cat_id}
            )
            db.add(obj)
            db.flush()
            template_map[int(row.get("id"))] = obj.id
        counts["recurring_expense_templates"] = len(template_map)

        income_count = 0
        for row in data["income"]:
            if row.get("income_type") not in ("regular", "extra"):
                raise BackupError("Backup contains an income record with an invalid type.")
            cat_id = income_cat_map.get(int(row.get("category_id") or 0))
            if cat_id is None:
                raise BackupError("Backup contains an income record with an unknown category.")
            obj = _make_row_object(Income, row, {"user_id": uid, "category_id": cat_id})
            obj.amount = Decimal(str(row.get("amount") or "0")).quantize(Decimal("0.01"))
            if obj.amount <= 0:
                raise BackupError("Backup contains an income record with an invalid amount.")
            if obj.created_at is None:
                obj.created_at = now
            db.add(obj)
            income_count += 1
        db.flush()
        counts["income"] = income_count

        expense_map: dict[int, int] = {}
        for row in data["expenses"]:
            if row.get("expense_type") not in ("fixed", "daily"):
                raise BackupError("Backup contains an expense with an invalid type.")
            if row.get("status") not in ("unpaid", "partially_paid", "paid"):
                raise BackupError("Backup contains an expense with an invalid status.")
            cat_id = expense_cat_map.get(int(row.get("category_id") or 0))
            if cat_id is None:
                raise BackupError("Backup contains an expense with an unknown category.")
            tpl_id = None
            if row.get("recurring_template_id") is not None:
                tpl_id = template_map.get(int(row.get("recurring_template_id")))
                if tpl_id is None:
                    raise BackupError("Backup contains an expense with an unknown template.")
            overrides = {"user_id": uid, "category_id": cat_id}
            if "recurring_template_id" in row:
                overrides["recurring_template_id"] = tpl_id
            obj = _make_row_object(Expense, row, overrides)
            if obj.amount is None or Decimal(str(row.get("amount") or "0")) <= 0:
                raise BackupError("Backup contains an expense with an invalid amount.")
            if obj.expense_date is None:
                raise BackupError("Backup contains an expense without a date.")
            if obj.created_at is None:
                obj.created_at = now
            db.add(obj)
            db.flush()
            expense_map[int(row.get("id"))] = obj.id
        counts["expenses"] = len(expense_map)

        payment_count = 0
        for row in data["expense_payments"]:
            exp_id = expense_map.get(int(row.get("expense_id") or 0))
            if exp_id is None:
                raise BackupError("Backup contains a payment for an unknown bill.")
            obj = _make_row_object(ExpensePayment, row, {"user_id": uid, "expense_id": exp_id})
            if obj.amount is None or Decimal(str(row.get("amount") or "0")) <= 0:
                raise BackupError("Backup contains a payment with an invalid amount.")
            if obj.payment_date is None:
                raise BackupError("Backup contains a payment without a date.")
            if obj.created_at is None:
                obj.created_at = now
            db.add(obj)
            payment_count += 1
        db.flush()
        counts["expense_payments"] = payment_count

        loan_map: dict[int, int] = {}
        for row in data["loans"]:
            if row.get("loan_type") not in ("borrowed", "lent"):
                raise BackupError("Backup contains a loan with an invalid type.")
            if row.get("status") not in ("outstanding", "partial", "settled"):
                raise BackupError("Backup contains a loan with an invalid status.")
            obj = _make_row_object(Loan, row, {"user_id": uid})
            if obj.original_amount is None or Decimal(str(row.get("original_amount") or "0")) <= 0:
                raise BackupError("Backup contains a loan with an invalid amount.")
            if obj.loan_date is None:
                raise BackupError("Backup contains a loan without a date.")
            if obj.created_at is None:
                obj.created_at = now
            db.add(obj)
            db.flush()
            loan_map[int(row.get("id"))] = obj.id
        counts["loans"] = len(loan_map)

        tx_count = 0
        for row in data["loan_transactions"]:
            loan_id = loan_map.get(int(row.get("loan_id") or 0))
            if loan_id is None:
                raise BackupError("Backup contains a loan transaction for an unknown loan.")
            if row.get("transaction_type") not in ("repayment", "receipt"):
                raise BackupError("Backup contains a loan transaction with an invalid type.")
            obj = _make_row_object(LoanTransaction, row, {"user_id": uid, "loan_id": loan_id})
            if obj.amount is None or Decimal(str(row.get("amount") or "0")) <= 0:
                raise BackupError("Backup contains a loan transaction with an invalid amount.")
            if obj.transaction_date is None:
                raise BackupError("Backup contains a loan transaction without a date.")
            if obj.created_at is None:
                obj.created_at = now
            db.add(obj)
            tx_count += 1
        db.flush()
        counts["loan_transactions"] = tx_count

        setting_count = 0
        seen_keys: set[str] = set()
        for row in data["user_settings"]:
            key = str(row.get("setting_key") or "")
            if key in seen_keys or (key not in USER_DEFAULTS and key != "opening_balance"):
                continue
            raw_value = row.get("setting_value")
            if key == "opening_balance":
                if raw_value is None or str(raw_value).strip() == "":
                    continue
                try:
                    raw_value = f"{Decimal(str(raw_value)).quantize(Decimal('0.01')):.2f}"
                except Exception:
                    raise BackupError("Backup contains an invalid opening balance.")
            seen_keys.add(key)
            db.add(
                UserSetting(
                    user_id=uid,
                    setting_key=key,
                    setting_value=None if raw_value is None else str(raw_value),
                    updated_at=_coerce(
                        UserSetting.__table__.columns["updated_at"], row.get("updated_at") or now.isoformat()
                    ),
                )
            )
            setting_count += 1
        counts["user_settings"] = setting_count

        db.commit()
    except BackupError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise BackupError("The backup content is invalid or conflicts with database constraints.")
    except Exception:
        db.rollback()
        raise BackupError("The backup could not be restored.")

    return {
        "filename": filename,
        "restored_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "counts": counts,
    }
