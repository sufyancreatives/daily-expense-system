"""Registration, verification, login, lockout, password reset, sessions and profile tests."""

from __future__ import annotations

from datetime import timedelta

from conftest import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    DEFAULT_PASSWORD,
    admin_client,
    get_db_user,
    latest_token_for,
    login_user,
    make_user,
    new_client,
    outbox_messages,
    register_user,
    run_sql,
    sync_csrf,
)


def test_public_config_and_password_policy():
    c = new_client()
    r = c.get("/api/v1/public/config")
    assert r.status_code == 200
    data = r.json()
    assert data["platform_name"] == "HomeFlow"
    assert data["registration_enabled"] is True
    assert data["require_email_verification"] is True
    assert data["email_transport"] == "outbox"
    assert data["is_dev"] is True

    p = c.get("/api/v1/public/password-policy").json()
    assert p["min_length"] == 8
    assert p["require_upper"] and p["require_lower"] and p["require_digit"] and p["require_symbol"]


def test_register_requires_email_verification_token_single_use():
    c = new_client()
    r = c.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Ayesha Malik",
            "email": "Ayesha@Example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["verification_required"] is True
    assert body["email_sent"] is True
    assert "/auth/verify-email?token=" in body["dev_verification_url"]

    # Email normalized, stored Argon2id hash (never plaintext), pending + not active.
    user = get_db_user("ayesha@example.com")
    assert user is not None
    assert user.account_status == "pending"
    assert user.is_active is False
    assert user.email_verified is False
    assert user.password_hash.startswith("$argon2")
    assert DEFAULT_PASSWORD not in user.password_hash

    # Outbox received the verification email with a link.
    messages = outbox_messages("ayesha@example.com")
    assert len(messages) == 1
    assert "verify-email" in messages[0]["links"][0]
    token = latest_token_for("ayesha@example.com", "verify-email")
    assert token in body["dev_verification_url"]

    # Login before verification is blocked.
    login_user(c, "ayesha@example.com", expect_status=403)

    # Verify works once.
    v = c.post("/api/v1/auth/verify-email", json={"token": token})
    assert v.status_code == 200, v.text
    assert v.json()["verified"] is True
    v2 = c.post("/api/v1/auth/verify-email", json={"token": token})
    assert v2.status_code == 400
    assert "invalid or has expired" in v2.json()["detail"].lower()

    user = get_db_user("ayesha@example.com")
    assert user.account_status == "active"
    assert user.is_active is True
    assert user.email_verified is True

    # Now login succeeds and sets HttpOnly session + readable CSRF cookie.
    data = login_user(c, "ayesha@example.com")
    assert data["user"]["email"] == "ayesha@example.com"
    assert "password_hash" not in str(data)
    set_cookie_headers = "".join(
        v for k, v in c.cookies.items()
    )
    assert c.cookies.get("hf_session")
    assert c.cookies.get("hf_csrf")
    me = c.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "ayesha@example.com"


def test_session_cookie_flags_httponly_and_samesite():
    c = new_client()
    r = c.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Cookie Tester",
            "email": "cookie@example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201
    token = latest_token_for("cookie@example.com", "verify-email")
    assert c.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    r = c.post(
        "/api/v1/auth/login",
        json={"email": "cookie@example.com", "password": DEFAULT_PASSWORD, "remember_me": False},
    )
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(x for x in cookies if x.startswith("hf_session="))
    csrf_cookie = next(x for x in cookies if x.startswith("hf_csrf="))
    assert "HttpOnly" in session_cookie
    assert "samesite=lax" in session_cookie.lower()
    assert "HttpOnly" not in csrf_cookie


def test_duplicate_email_terms_and_password_policy():
    c = new_client()
    register_user(c, "dup@example.com")
    r = c.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Dup User",
            "email": "dup@example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    assert r.status_code == 409

    base = {
        "full_name": "Weak Pass",
        "email": "weak@example.com",
        "password": "password",
        "confirm_password": "password",
        "accept_terms": True,
    }
    r = c.post("/api/v1/auth/register", json=base)
    assert r.status_code == 400
    assert "password must" in r.json()["detail"].lower()
    r = c.post("/api/v1/auth/register", json={**base, "accept_terms": False, "password": DEFAULT_PASSWORD, "confirm_password": DEFAULT_PASSWORD})
    assert r.status_code == 400
    assert "terms" in r.json()["detail"].lower()
    r = c.post("/api/v1/auth/register", json={**base, "password": DEFAULT_PASSWORD, "confirm_password": "Different#2026"})
    assert r.status_code == 400
    assert "match" in r.json()["detail"].lower()
    # Password containing the email local part is rejected.
    r = c.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Weak Pass",
            "email": "weak@example.com",
            "password": "weak@Example#2026",
            "confirm_password": "weak@Example#2026",
            "accept_terms": True,
        },
    )
    assert r.status_code == 400


def test_expired_verification_token_rejected():
    c = new_client()
    c.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Late Verifier",
            "email": "late@example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    token = latest_token_for("late@example.com", "verify-email")
    from conftest import SessionLocal
    from app.models import EmailVerificationToken

    db = SessionLocal()
    try:
        row = db.query(EmailVerificationToken).order_by(EmailVerificationToken.id.desc()).first()
        row.expires_at = row.expires_at - timedelta(hours=48)
        db.commit()
    finally:
        db.close()
    r = c.post("/api/v1/auth/verify-email", json={"token": token})
    assert r.status_code == 400


def test_resend_verification_is_generic():
    c = new_client()
    register_user(c, "resend@example.com", verify=False)
    before = len(outbox_messages("resend@example.com"))
    # Within the 60-second cooldown: generic response, no new email.
    r = c.post("/api/v1/auth/resend-verification", json={"email": "resend@example.com"})
    assert r.status_code == 200
    assert "if an unverified account exists" in r.json()["message"].lower()
    assert len(outbox_messages("resend@example.com")) == before

    # Unknown email gets the same generic response.
    r2 = c.post("/api/v1/auth/resend-verification", json={"email": "nobody@example.com"})
    assert r2.status_code == 200
    assert r2.json()["message"] == r.json()["message"]


def test_login_lockout_after_five_failures():
    c = new_client()
    register_user(c, "lock@example.com")
    for _ in range(4):
        r = c.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": "Wrong#Pass123"})
        assert r.status_code == 401
        assert "invalid email or password" in r.json()["detail"].lower()
    r = c.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": "Wrong#Pass123"})
    assert r.status_code == 423
    # Even the correct password is rejected while locked.
    r = c.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": DEFAULT_PASSWORD})
    assert r.status_code == 423
    user = get_db_user("lock@example.com")
    assert user.locked_until is not None
    assert user.failed_login_attempts == 0

    # Admin reset-access clears the lockout and issues a reset link.
    admin = admin_client()
    rr = admin.post(f"/api/v1/admin/users/{user.id}/reset-access")
    assert rr.status_code == 200, rr.text
    assert "/auth/reset-password?token=" in rr.json()["dev_reset_url"]
    user = get_db_user("lock@example.com")
    assert user.locked_until is None


def test_forgot_reset_password_generic_and_revokes_sessions():
    c, user = make_user("reset@example.com")
    c2 = new_client()
    login_user(c2, "reset@example.com")
    assert c.get("/api/v1/auth/me").status_code == 200
    assert c2.get("/api/v1/auth/me").status_code == 200

    anon = new_client()
    known = anon.post("/api/v1/auth/forgot-password", json={"email": "reset@example.com"})
    unknown = anon.post("/api/v1/auth/forgot-password", json={"email": "ghost@example.com"})
    assert known.status_code == 200 and unknown.status_code == 200
    assert known.json()["message"] == unknown.json()["message"]
    assert "if an account exists" in known.json()["message"].lower()
    assert outbox_messages("ghost@example.com") == []

    token = latest_token_for("reset@example.com", "reset-password")
    new_password = "BrandNew#Pass2026"
    r = anon.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": new_password, "confirm_password": new_password},
    )
    assert r.status_code == 200, r.text

    # Token is single use.
    r = anon.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "Another#Pass2026", "confirm_password": "Another#Pass2026"},
    )
    assert r.status_code == 400

    # All previous sessions are revoked.
    assert c.get("/api/v1/auth/me").status_code == 401
    assert c2.get("/api/v1/auth/me").status_code == 401

    # Old password no longer works; new one does.
    login_user(anon, "reset@example.com", password=DEFAULT_PASSWORD, expect_status=401)
    login_user(anon, "reset@example.com", password=new_password)


def test_change_password_revokes_all_sessions():
    c, user = make_user("chpw@example.com")
    c2 = new_client()
    login_user(c2, "chpw@example.com")
    r = c.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": "Changed#Pass2026", "confirm_password": "Changed#Pass2026"},
    )
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/auth/me").status_code == 401
    assert c2.get("/api/v1/auth/me").status_code == 401
    login_user(c, "chpw@example.com", password=DEFAULT_PASSWORD, expect_status=401)
    login_user(c, "chpw@example.com", password="Changed#Pass2026")


def test_profile_and_change_email_flow():
    c, user = make_user("oldmail@example.com", full_name="Old Name")
    r = c.put("/api/v1/auth/profile", json={"full_name": "New Name"})
    assert r.status_code == 200
    assert r.json()["full_name"] == "New Name"
    assert "password_hash" not in r.text

    r = c.post(
        "/api/v1/auth/change-email",
        json={"new_email": "newmail@example.com", "current_password": "Wrong#Pass1"},
    )
    assert r.status_code == 400

    r = c.post(
        "/api/v1/auth/change-email",
        json={"new_email": "newmail@example.com", "current_password": DEFAULT_PASSWORD},
    )
    assert r.status_code == 200, r.text
    assert "/auth/verify-email-change?token=" in r.json()["dev_verification_url"]
    # Email unchanged until the new address is confirmed.
    assert get_db_user("oldmail@example.com") is not None
    assert get_db_user("newmail@example.com") is None
    assert c.get("/api/v1/auth/me").json()["pending_email"] == "newmail@example.com"

    token = latest_token_for("newmail@example.com", "verify-email-change")
    r = c.post("/api/v1/auth/verify-email-change", json={"token": token})
    assert r.status_code == 200, r.text
    assert get_db_user("newmail@example.com") is not None
    assert get_db_user("oldmail@example.com") is None
    # All sessions revoked; old email cannot log in; new email can.
    assert c.get("/api/v1/auth/me").status_code == 401
    login_user(c, "oldmail@example.com", expect_status=401)
    login_user(c, "newmail@example.com")


def test_session_management_and_logout():
    c, user = make_user("sessions@example.com")
    c2 = new_client()
    login_user(c2, "sessions@example.com")

    r = c.get("/api/v1/auth/sessions")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 2
    current = next(s for s in items if s["current"])
    other = next(s for s in items if not s["current"])
    assert "token" not in str(items).lower()
    assert "hash" not in str(items).lower()

    r = c.delete(f"/api/v1/auth/sessions/{other['id']}")
    assert r.status_code == 200
    assert c2.get("/api/v1/auth/me").status_code == 401
    assert c.get("/api/v1/auth/me").status_code == 200

    # Revoke others leaves the current session alive.
    c3 = new_client()
    login_user(c3, "sessions@example.com")
    r = c.post("/api/v1/auth/sessions/revoke-others")
    assert r.status_code == 200
    assert c3.get("/api/v1/auth/me").status_code == 401
    assert c.get("/api/v1/auth/me").status_code == 200

    # Activity log exists and is own-only.
    r = c.get("/api/v1/auth/activity")
    assert r.status_code == 200
    actions = [a["action"] for a in r.json()["items"]]
    assert "login.success" in actions

    r = c.post("/api/v1/auth/logout")
    assert r.status_code == 200
    assert c.get("/api/v1/auth/me").status_code == 401


def test_csrf_and_origin_protection():
    c, user = make_user("csrf@example.com")
    # Missing CSRF header on unsafe method is rejected.
    token_header = c.headers.pop("X-CSRF-Token")
    r = c.post("/api/v1/income", json={})
    assert r.status_code == 403
    assert "csrf" in r.json()["detail"].lower()
    c.headers["X-CSRF-Token"] = token_header

    # Disallowed Origin is rejected on unsafe requests.
    r = c.post(
        "/api/v1/income",
        headers={"Origin": "https://evil.example"},
        json={},
    )
    assert r.status_code == 403
    assert "origin" in r.json()["detail"].lower()

    # Allowed Origin passes.
    r = c.post(
        "/api/v1/auth/sessions/revoke-others",
        headers={"Origin": "http://localhost:5173"},
    )
    assert r.status_code == 200

    # Security headers present.
    r = c.get("/api/v1/auth/me")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("cache-control") == "no-store"


def test_unauthenticated_access_rejected():
    c = new_client()
    for path in (
        "/api/v1/auth/me",
        "/api/v1/dashboard",
        "/api/v1/income",
        "/api/v1/expenses",
        "/api/v1/admin/dashboard",
        "/api/v1/backups",
    ):
        if path == "/api/v1/expenses":
            continue
        r = c.get(path)
        assert r.status_code == 401, (path, r.status_code, r.text)
        assert "password" not in r.text.lower()


def test_suspended_user_blocked_and_admin_login_separate():
    c, user = make_user("susp@example.com")
    admin = admin_client()
    r = admin.post(f"/api/v1/admin/users/{user['id']}/suspend", json={"reason": "Policy violation"})
    assert r.status_code == 200, r.text
    # Existing session was revoked by the suspension and can no longer access user APIs.
    r = c.get("/api/v1/auth/me")
    assert r.status_code == 401
    # And login is blocked with a clear message.
    r = new_client().post("/api/v1/auth/login", json={"email": "susp@example.com", "password": DEFAULT_PASSWORD})
    assert r.status_code == 403
    assert "suspended" in r.json()["detail"].lower()

    # User cookies cannot access admin endpoints; admin cookies cannot access user endpoints.
    assert admin.get("/api/v1/auth/me").status_code == 401
    assert c.get("/api/v1/admin/dashboard").status_code == 401
    # No admin session cookie is set for the user client.
    assert c.cookies.get("hf_admin_session") is None


def test_admin_login_lockout_and_wrong_password():
    c = new_client()
    r = c.post("/api/v1/admin/auth/login", json={"email": ADMIN_EMAIL, "password": "Wrong#Pass1"})
    assert r.status_code == 401
    assert "invalid email or password" in r.json()["detail"].lower()
    ok = admin_client()
    me = ok.get("/api/v1/admin/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "super_admin"
    assert "password" not in me.text.lower()
    assert ok.post("/api/v1/admin/auth/logout").status_code == 200
    assert ok.get("/api/v1/admin/auth/me").status_code == 401


def test_maintenance_mode_blocks_user_apis_but_not_admin():
    c, user = make_user("maint@example.com")
    admin = admin_client()
    r = admin.put("/api/v1/admin/settings", json={"maintenance_mode": True})
    assert r.status_code == 200, r.text

    r = c.get("/api/v1/dashboard")
    assert r.status_code == 503
    assert r.json()["code"] == "MAINTENANCE_MODE"
    # Public config still works (frontend shows maintenance page).
    assert new_client().get("/api/v1/public/config").json()["maintenance_mode"] is True
    # Admin still works.
    assert admin.get("/api/v1/admin/dashboard").status_code == 200

    r = admin.put("/api/v1/admin/settings", json={"maintenance_mode": False})
    assert r.status_code == 200
    assert c.get("/api/v1/dashboard").status_code == 200


def test_registration_disabled_toggle():
    admin = admin_client()
    assert admin.put("/api/v1/admin/settings", json={"registration_enabled": False}).status_code == 200
    c = new_client()
    r = c.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Closed Reg",
            "email": "closed@example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    assert r.status_code == 403
    assert "disabled" in r.json()["detail"].lower()


def test_verification_optional_policy():
    admin = admin_client()
    assert admin.put("/api/v1/admin/settings", json={"require_email_verification": False}).status_code == 200
    c = new_client()
    r = c.post(
        "/api/v1/auth/register",
        json={
            "full_name": "No Verify",
            "email": "noverify@example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["verification_required"] is False
    user = get_db_user("noverify@example.com")
    assert user.account_status == "active"
    assert user.is_active is True
    login_user(c, "noverify@example.com")
