"""SQLite database access, schema migrations and reference data seeding.

The whole application shares one :class:`Database` instance. Every write that
touches more than one row runs inside ``with db.transaction():`` so financial
changes and their audit entries commit or roll back together.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.config import SCHEMA_VERSION
from app.utils.date_helpers import now_iso

# ---------------------------------------------------------------------------
# Permission catalogue (seeded into `permissions`)
# ---------------------------------------------------------------------------
PERMISSIONS: list[tuple[str, str]] = [
    ("dashboard.view", "View the dashboard and monthly history"),
    ("income.view", "View income records"),
    ("income.create", "Add income records"),
    ("income.update", "Edit income records"),
    ("income.delete", "Delete income records"),
    ("expenses.view", "View expenses and recurring templates"),
    ("expenses.create", "Add expenses, record payments and generate recurring bills"),
    ("expenses.update", "Edit expenses, payments and recurring templates"),
    ("expenses.delete", "Delete expenses"),
    ("loans.view", "View udhar / loan records"),
    ("loans.create", "Add loan records and repayments"),
    ("loans.update", "Edit loan records and repayments"),
    ("loans.delete", "Delete loan records and repayments"),
    ("reports.view", "View reports"),
    ("reports.export", "Export and print reports"),
    ("categories.manage", "Manage income and expense categories"),
    ("users.manage", "Manage users, roles and password resets"),
    ("settings.manage", "Change application, financial and security settings"),
    ("backup.create", "Create encrypted backups"),
    ("backup.restore", "Restore encrypted backups"),
    ("audit_logs.view", "View the audit log"),
]

ROLE_DEFINITIONS: dict[str, list[str]] = {
    "Admin": [key for key, _ in PERMISSIONS],
    "Accountant": [
        "dashboard.view",
        "income.view", "income.create", "income.update", "income.delete",
        "expenses.view", "expenses.create", "expenses.update", "expenses.delete",
        "loans.view", "loans.create", "loans.update", "loans.delete",
        "reports.view", "reports.export",
    ],
    "Viewer": ["dashboard.view", "reports.view"],
}

DEFAULT_SETTINGS: dict[str, str] = {
    "household_name": "My Household",
    "currency": "PKR",
    "theme": "light",
    "session_timeout_minutes": "10",
    "max_failed_logins": "5",
    "lockout_minutes": "15",
    "min_password_length": "10",
    "backup_reminder_days": "7",
    "last_backup_at": "",
    "opening_cash_balance": "0",
    "opening_balance_date": "",
    "auto_generate_recurring": "1",
}

DEFAULT_INCOME_CATEGORIES = ["Salary", "Business", "Side work", "Other"]
DEFAULT_FIXED_EXPENSE_CATEGORIES = ["Home ration", "Utilities", "Petrol", "Groceries", "Other"]
DEFAULT_EXTRA_EXPENSE_CATEGORIES = ["Vegetables", "Meat", "Pocket money", "Other"]

# ---------------------------------------------------------------------------
# Schema (migration 1)
# ---------------------------------------------------------------------------
SCHEMA_V1 = """
CREATE TABLE roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE permissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    permission_key TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE role_permissions (
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role_id INTEGER NOT NULL REFERENCES roles(id),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    failed_login_attempts INTEGER NOT NULL DEFAULT 0 CHECK (failed_login_attempts >= 0),
    locked_until TEXT,
    password_changed_at TEXT NOT NULL,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE user_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_activity_at TEXT NOT NULL,
    expires_at TEXT,
    revoked_at TEXT,
    revoked_reason TEXT
);
CREATE INDEX idx_sessions_user ON user_sessions(user_id);

CREATE TABLE income_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE expense_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE,
    expense_type TEXT NOT NULL CHECK (expense_type IN ('fixed', 'extra')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (name, expense_type)
);

CREATE TABLE recurring_expense_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES expense_categories(id),
    title TEXT NOT NULL,
    expected_amount REAL NOT NULL CHECK (expected_amount > 0),
    due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31),
    notes TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE income (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES income_categories(id),
    title TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    income_type TEXT NOT NULL CHECK (income_type IN ('regular', 'extra')),
    received_date TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by INTEGER REFERENCES users(id)
);
CREATE INDEX idx_income_date ON income(received_date);
CREATE INDEX idx_income_category ON income(category_id);

CREATE TABLE expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES expense_categories(id),
    recurring_template_id INTEGER REFERENCES recurring_expense_templates(id),
    title TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    expected_amount REAL CHECK (expected_amount IS NULL OR expected_amount >= 0),
    paid_amount REAL NOT NULL DEFAULT 0 CHECK (paid_amount >= 0),
    expense_type TEXT NOT NULL CHECK (expense_type IN ('fixed', 'extra')),
    status TEXT NOT NULL DEFAULT 'unpaid' CHECK (status IN ('unpaid', 'partially_paid', 'paid')),
    expense_date TEXT NOT NULL,
    billing_month TEXT NOT NULL,
    due_date TEXT,
    paid_date TEXT,
    payment_method TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by INTEGER REFERENCES users(id),
    CHECK (paid_amount <= amount + 0.000001)
);
-- One generated bill per recurring template per month. Soft-deleted rows are
-- kept in the index on purpose so a deleted bill is never regenerated.
CREATE UNIQUE INDEX uq_recurring_template_month
    ON expenses(recurring_template_id, billing_month)
    WHERE recurring_template_id IS NOT NULL;
CREATE INDEX idx_expenses_date ON expenses(expense_date);
CREATE INDEX idx_expenses_month ON expenses(billing_month);
CREATE INDEX idx_expenses_category ON expenses(category_id);

CREATE TABLE expense_payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_id INTEGER NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
    amount REAL NOT NULL CHECK (amount > 0),
    payment_date TEXT NOT NULL,
    payment_method TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by INTEGER REFERENCES users(id)
);
CREATE INDEX idx_payments_expense ON expense_payments(expense_id);
CREATE INDEX idx_payments_date ON expense_payments(payment_date);

CREATE TABLE loans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_name TEXT NOT NULL,
    contact_number TEXT,
    loan_type TEXT NOT NULL CHECK (loan_type IN ('borrowed', 'lent')),
    original_amount REAL NOT NULL CHECK (original_amount > 0),
    loan_date TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'partially_paid', 'paid')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by INTEGER REFERENCES users(id)
);
CREATE INDEX idx_loans_type ON loans(loan_type);
CREATE INDEX idx_loans_date ON loans(loan_date);

CREATE TABLE loan_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    loan_id INTEGER NOT NULL REFERENCES loans(id) ON DELETE CASCADE,
    transaction_type TEXT NOT NULL CHECK (transaction_type IN ('repayment_made', 'repayment_received')),
    amount REAL NOT NULL CHECK (amount > 0),
    transaction_date TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by INTEGER REFERENCES users(id)
);
CREATE INDEX idx_loan_tx_loan ON loan_transactions(loan_id);
CREATE INDEX idx_loan_tx_date ON loan_transactions(transaction_date);
CREATE INDEX idx_loan_tx_type_date ON loan_transactions(transaction_type, transaction_date);

CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT,
    entity_id INTEGER,
    old_values TEXT,
    new_values TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_audit_created ON audit_logs(created_at);
CREATE INDEX idx_audit_user ON audit_logs(user_id);

CREATE TABLE app_settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    setting_key TEXT NOT NULL UNIQUE,
    setting_value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _seed_reference_data(conn: sqlite3.Connection) -> None:
    """Insert roles, permissions, default settings and starter categories."""
    ts = now_iso()
    for role_name in ROLE_DEFINITIONS:
        conn.execute("INSERT INTO roles (name) VALUES (?)", (role_name,))
    for key, description in PERMISSIONS:
        conn.execute(
            "INSERT INTO permissions (permission_key, description) VALUES (?, ?)",
            (key, description),
        )
    role_ids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM roles")}
    permission_ids = {
        row["permission_key"]: row["id"]
        for row in conn.execute("SELECT id, permission_key FROM permissions")
    }
    for role_name, keys in ROLE_DEFINITIONS.items():
        for key in keys:
            conn.execute(
                "INSERT INTO role_permissions (role_id, permission_id) VALUES (?, ?)",
                (role_ids[role_name], permission_ids[key]),
            )
    for key, value in DEFAULT_SETTINGS.items():
        conn.execute(
            "INSERT INTO app_settings (setting_key, setting_value, updated_at) VALUES (?, ?, ?)",
            (key, value, ts),
        )
    for name in DEFAULT_INCOME_CATEGORIES:
        conn.execute(
            "INSERT INTO income_categories (name, is_active, created_at, updated_at) VALUES (?, 1, ?, ?)",
            (name, ts, ts),
        )
    for name in DEFAULT_FIXED_EXPENSE_CATEGORIES:
        conn.execute(
            "INSERT INTO expense_categories (name, expense_type, is_active, created_at, updated_at) "
            "VALUES (?, 'fixed', 1, ?, ?)",
            (name, ts, ts),
        )
    for name in DEFAULT_EXTRA_EXPENSE_CATEGORIES:
        conn.execute(
            "INSERT INTO expense_categories (name, expense_type, is_active, created_at, updated_at) "
            "VALUES (?, 'extra', 1, ?, ?)",
            (name, ts, ts),
        )


def _apply_v1(db: "Database") -> None:
    # executescript() manages its own transaction, so DDL runs first and the
    # seed data + version bump are then committed together.
    db.conn.executescript(SCHEMA_V1)
    with db.transaction():
        _seed_reference_data(db.conn)
        db.conn.execute("PRAGMA user_version = 1")


MIGRATIONS = {1: _apply_v1}


class Database:
    """Owns the SQLite connection and exposes transaction helpers."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        self._tx_depth = 0

    # -- connection management ------------------------------------------------
    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        return self._conn

    def connect(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn
        conn = sqlite3.connect(str(self.path), isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("PRAGMA synchronous = FULL")
        conn.execute("PRAGMA busy_timeout = 5000")
        self._conn = conn
        self._tx_depth = 0
        return conn

    def close(self) -> None:
        if self._conn is not None:
            try:
                if self._tx_depth > 0:
                    self._conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            self._conn.close()
            self._conn = None
            self._tx_depth = 0

    # -- transactions ---------------------------------------------------------
    @contextmanager
    def transaction(self):
        """Run a block atomically. Nested calls join the outer transaction."""
        conn = self.conn
        if self._tx_depth > 0:
            self._tx_depth += 1
            try:
                yield conn
            finally:
                self._tx_depth -= 1
            return
        conn.execute("BEGIN IMMEDIATE")
        self._tx_depth = 1
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            self._tx_depth = 0

    # -- schema ---------------------------------------------------------------
    def schema_version(self) -> int:
        row = self.conn.execute("PRAGMA user_version").fetchone()
        return int(row[0]) if row else 0

    def migrate(self) -> None:
        version = self.schema_version()
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                "This database was created by a newer version of HomeFlow "
                f"(schema {version}, supported {SCHEMA_VERSION})."
            )
        for target in range(version + 1, SCHEMA_VERSION + 1):
            MIGRATIONS[target](self)

    # -- maintenance ----------------------------------------------------------
    def integrity_check(self) -> bool:
        row = self.conn.execute("PRAGMA integrity_check").fetchone()
        return bool(row) and str(row[0]).lower() == "ok"

    def backup_to(self, destination: Path | str) -> None:
        """Write a consistent snapshot using SQLite's online backup API."""
        dest = sqlite3.connect(str(destination))
        try:
            self.conn.backup(dest)
        finally:
            dest.close()

    def table_names(self) -> set[str]:
        rows = self.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        return {row["name"] for row in rows}

    def earliest_data_month(self) -> str | None:
        """Earliest month that has any financial record (for month selectors)."""
        row = self.conn.execute(
            """
            SELECT MIN(m) FROM (
                SELECT MIN(received_date) AS m FROM income WHERE deleted_at IS NULL
                UNION ALL
                SELECT MIN(expense_date) AS m FROM expenses WHERE deleted_at IS NULL
                UNION ALL
                SELECT MIN(transaction_date) AS m FROM loan_transactions WHERE deleted_at IS NULL
                UNION ALL
                SELECT MIN(loan_date) AS m FROM loans WHERE deleted_at IS NULL
            )
            """
        ).fetchone()
        value = row[0] if row else None
        return str(value)[:7] if value else None


def open_database(path: Path | str) -> Database:
    """Connect and migrate in one step."""
    db = Database(path)
    db.connect()
    db.migrate()
    return db
