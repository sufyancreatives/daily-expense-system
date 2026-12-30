"""Pytest configuration for the HomeFlow backend API tests.

Uses the dedicated MySQL test database (`homeflow_test`) with an isolated
backup directory and JSON mail outbox. No SQLite fallback anywhere.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

TMP_DIR = Path(tempfile.mkdtemp(prefix="homeflow_test_"))
BACKUP_DIR = TMP_DIR / "backups"
OUTBOX_DIR = TMP_DIR / "outbox"

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = (
    "mysql+pymysql://homeflow:Homeflow%23Dev2026@127.0.0.1:3306/homeflow_test?charset=utf8mb4"
)
os.environ["SECRET_KEY"] = "unit-test-secret-key-homeflow-0123456789abcdef"
os.environ["COOKIE_SECURE"] = "false"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
os.environ["CORS_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"
os.environ["BACKUP_DIR"] = str(BACKUP_DIR)
os.environ["OUTBOX_DIR"] = str(OUTBOX_DIR)
os.environ["EMAIL_TRANSPORT"] = "outbox"
os.environ["SMTP_HOST"] = ""
os.environ["SUPER_ADMIN_EMAIL"] = "admin@homeflow.app"
os.environ["SUPER_ADMIN_NAME"] = "Platform Administrator"
os.environ["SUPER_ADMIN_PASSWORD"] = "Strong#Pass2026"
os.environ["ARGON2_TIME_COST"] = "1"
os.environ["ARGON2_MEMORY_COST"] = "8192"
os.environ["ARGON2_PARALLELISM"] = "1"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import models  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.rate_limit import clear_all_rate_limits  # noqa: E402
from app.services.backup import PLATFORM_WIPE_TABLES  # noqa: E402
from app.services.bootstrap import bootstrap  # noqa: E402
from main import app  # noqa: E402

ADMIN_EMAIL = "admin@homeflow.app"
ADMIN_PASSWORD = "Strong#Pass2026"
DEFAULT_PASSWORD = "Passw0rd#2026"


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------
def clean_everything() -> None:
    """Wipe every table in the test database (child-first order)."""
    with engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in PLATFORM_WIPE_TABLES:
            conn.execute(text(f"DELETE FROM `{table}`"))
        conn.execute(text("ALTER TABLE `users` AUTO_INCREMENT = 1"))
        conn.execute(text("ALTER TABLE `platform_admins` AUTO_INCREMENT = 1"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    for directory in (BACKUP_DIR, OUTBOX_DIR):
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)


def sync_csrf(client: TestClient, cookie_name: str = "hf_csrf") -> None:
    token = client.cookies.get(cookie_name)
    if token:
        client.headers["X-CSRF-Token"] = token
    else:
        client.headers.pop("X-CSRF-Token", None)


def new_client() -> TestClient:
    """A fresh HTTP client with its own cookie jar (simulates a separate browser)."""
    return TestClient(app, base_url="http://testserver")


def outbox_messages(to: str | None = None) -> list[dict]:
    if not OUTBOX_DIR.is_dir():
        return []
    items = []
    for path in sorted(OUTBOX_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if to is None or record.get("to", "").lower() == to.lower():
            record["_file"] = path.name
            items.append(record)
    return items


def latest_token_for(to: str, path_fragment: str) -> str:
    """Extract the newest link token for a given path (verify-email / reset-password)."""
    messages = outbox_messages(to)
    for message in reversed(messages):
        for link in message.get("links", []):
            if path_fragment in link and "token=" in link:
                return link.split("token=", 1)[1].split("&", 1)[0]
    raise AssertionError(f"No outbox email with a {path_fragment} link for {to}")


def register_user(
    client: TestClient,
    email: str,
    password: str = DEFAULT_PASSWORD,
    full_name: str | None = None,
    verify: bool = True,
) -> dict:
    """Register a user through the public API and (by default) verify their email."""
    name = full_name or email.split("@")[0].replace(".", " ").title()
    r = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    if data.get("verification_required") and verify:
        token = latest_token_for(email, "verify-email")
        v = client.post("/api/v1/auth/verify-email", json={"token": token})
        assert v.status_code == 200, v.text
    return data


def login_user(
    client: TestClient,
    email: str,
    password: str = DEFAULT_PASSWORD,
    remember_me: bool = False,
    expect_status: int = 200,
) -> dict:
    r = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "remember_me": remember_me},
    )
    assert r.status_code == expect_status, r.text
    sync_csrf(client, "hf_csrf")
    return r.json()


def make_user(email: str, password: str = DEFAULT_PASSWORD, full_name: str | None = None) -> tuple[TestClient, dict]:
    """Create a registered+verified user and return (logged-in client, user dict)."""
    c = new_client()
    register_user(c, email, password=password, full_name=full_name)
    data = login_user(c, email, password=password)
    return c, data["user"]


def admin_client(expect_status: int = 200) -> TestClient:
    c = new_client()
    r = c.post("/api/v1/admin/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == expect_status, r.text
    sync_csrf(c, "hf_admin_csrf")
    return c


def get_db_user(email: str) -> models.User:
    db = SessionLocal()
    try:
        return db.query(models.User).filter(models.User.email == email).first()
    finally:
        db.close()


def run_sql(statement: str, **params):
    with engine.begin() as conn:
        return conn.execute(text(statement), params)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session", autouse=True)
def _database():
    with TestClient(app):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            bootstrap(db)
        finally:
            db.close()
        yield


@pytest.fixture(autouse=True)
def clean_state(_database):
    clear_all_rate_limits()
    clean_everything()
    db = SessionLocal()
    try:
        bootstrap(db)
    finally:
        db.close()
    clear_all_rate_limits()
    yield
    clear_all_rate_limits()


def get_categories(client: TestClient) -> dict:
    r = client.get("/api/v1/categories")
    assert r.status_code == 200, r.text
    return r.json()


def pick_categories(client: TestClient) -> tuple[dict, dict, dict]:
    cats = get_categories(client)
    return cats["income"][0], cats["expense_fixed"][0], cats["expense_daily"][0]


def create_income(
    client: TestClient,
    category_id: int,
    amount: str,
    received_date: str,
    income_type: str = "regular",
    title: str = "Test income",
) -> dict:
    r = client.post(
        "/api/v1/income",
        json={
            "title": title,
            "amount": amount,
            "received_date": received_date,
            "income_type": income_type,
            "category_id": category_id,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def create_daily(
    client: TestClient,
    category_id: int,
    amount: str,
    expense_date: str,
    title: str = "Test expense",
) -> dict:
    r = client.post(
        "/api/v1/daily-expenses",
        json={
            "title": title,
            "amount": amount,
            "expense_date": expense_date,
            "category_id": category_id,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def create_template(
    client: TestClient,
    category_id: int,
    amount: str,
    due_day: int = 5,
    title: str = "Monthly bill",
) -> dict:
    r = client.post(
        "/api/v1/expense-templates",
        json={
            "title": title,
            "category_id": category_id,
            "expected_amount": amount,
            "due_day": due_day,
            "is_active": True,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def generate_bills(client: TestClient, month: str, template_id: int | None = None) -> dict:
    body: dict = {"month": month}
    if template_id is not None:
        body["template_id"] = template_id
    r = client.post("/api/v1/expense-templates/generate", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def pay_bill(client: TestClient, bill_id: int, amount: str, payment_date: str) -> dict:
    r = client.post(
        f"/api/v1/fixed-expenses/{bill_id}/payments",
        json={"amount": amount, "payment_date": payment_date},
    )
    assert r.status_code == 201, r.text
    return r.json()


def create_loan(
    client: TestClient,
    loan_type: str,
    person_name: str,
    amount: str,
    loan_date: str,
) -> dict:
    r = client.post(
        "/api/v1/loans",
        json={
            "loan_type": loan_type,
            "person_name": person_name,
            "original_amount": amount,
            "loan_date": loan_date,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def add_loan_tx(client: TestClient, loan_id: int, amount: str, tx_date: str) -> dict:
    r = client.post(
        f"/api/v1/loans/{loan_id}/transactions",
        json={"amount": amount, "transaction_date": tx_date},
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def admin():
    return admin_client()


@pytest.fixture
def user_a():
    return make_user("alice@example.com", full_name="Alice Khan")


@pytest.fixture
def user_b():
    return make_user("bob@example.com", full_name="Bob Ahmed")
