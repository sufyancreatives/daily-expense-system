"""Super Admin Panel tests: auth, users, settings, reports, audit logs,
support access, platform backups. Privacy rule: admin only sees account-level
info and counts - never financial amounts or passwords/tokens."""

from __future__ import annotations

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
    sync_csrf,
)


def _headers(client, cookie_name: str = "hf_admin_csrf") -> None:
    sync_csrf(client, cookie_name)


def test_admin_login_and_logout():
    c = new_client()
    r = c.post(
        "/api/v1/admin/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.text
    assert c.cookies.get("hf_admin_session")
    assert c.cookies.get("hf_admin_csrf")
    me = c.get("/api/v1/admin/auth/me")
    assert me.status_code == 200
    data = me.json()
    assert data["email"] == ADMIN_EMAIL
    assert data["role"] == "super_admin"
    assert "password" not in str(data).lower()

    # Wrong password is generic.
    r2 = c.post(
        "/api/v1/admin/auth/login",
        json={"email": ADMIN_EMAIL, "password": "Wrong#Pass1"},
    )
    assert r2.status_code == 401
    assert "invalid email or password" in r2.json()["detail"].lower()

    # Lockout after failures with wrong password.
    for _ in range(4):
        c.post("/api/v1/admin/auth/login", json={"email": ADMIN_EMAIL, "password": "Wrong#Pass1"})
    r3 = c.post("/api/v1/admin/auth/login", json={"email": ADMIN_EMAIL, "password": "Wrong#Pass1"})
    assert r3.status_code == 423

    # Correct password still rejected while locked.
    r4 = c.post("/api/v1/admin/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r4.status_code == 423

    # Clear the lockout directly (simulating admin cooldown/relief) and log in again.
    from conftest import run_sql
    run_sql("UPDATE platform_admins SET failed_login_attempts=0, locked_until=NULL WHERE email=:e", e=ADMIN_EMAIL)
    ok = new_client()
    r5 = ok.post("/api/v1/admin/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r5.status_code == 200
    sync_csrf(ok, "hf_admin_csrf")
    r6 = ok.post("/api/v1/admin/auth/logout")
    assert r6.status_code == 200
    assert ok.get("/api/v1/admin/auth/me").status_code == 401


def test_admin_dashboard_shape():
    admin = admin_client()
    board = admin.get("/api/v1/admin/dashboard").json()
    assert board["cards"]["total_users"] == 0
    assert board["cards"]["active_users"] == 0
    assert board["cards"]["verified_users"] == 0
    assert board["charts"]["registration_growth"] is not None
    assert board["charts"]["monthly_active_users"] is not None
    assert board["charts"]["daily_registrations"] is not None
    assert board["charts"]["status_breakdown"] is not None
    assert board["charts"]["verification_breakdown"] is not None
    # Never any financial keys.
    assert "income" not in str(board).lower() and "expense" not in str(board).lower()


def test_admin_user_lifecycle():
    alice_c, _ = make_user("alice-admin@example.com", full_name="Alice Admin Test")
    alice = alice_c.get("/api/v1/auth/me").json()
    admin = admin_client()

    # List users shows account-level info only.
    users = admin.get("/api/v1/admin/users").json()
    assert users["total"] == 1
    row = users["items"][0]
    assert row["email"] == "alice-admin@example.com"
    assert row["account_status"] == "active"
    assert "password" not in str(row).lower()

    # Detail shows counts only, no amounts.
    detail = admin.get(f"/api/v1/admin/users/{alice['id']}").json()
    assert detail["email"] == "alice-admin@example.com"
    assert detail["account_status"] == "active"
    assert "counts" in detail
    assert detail["counts"]["income_records"] == 0
    assert detail["counts"]["active_sessions"] >= 1
    assert detail["activity_summary"]["login_count"] >= 1
    # Privacy: no financial amounts, notes, persons or categories names.
    text = str(detail)
    for banned in ("amount", "rs.", "balance", "salary", "person", "category"):
        assert banned not in text.lower(), banned

    # Deactivate: account + all sessions revoked.
    r = admin.post(f"/api/v1/admin/users/{alice['id']}/deactivate")
    assert r.status_code == 200, r.text
    assert r.json()["user"]["account_status"] == "inactive"
    assert alice_c.get("/api/v1/auth/me").status_code == 401
    detail = admin.get(f"/api/v1/admin/users/{alice['id']}").json()
    assert detail["is_active"] is False

    # Reactivate: account becomes active again (email was verified at registration).
    r = admin.post(f"/api/v1/admin/users/{alice['id']}/reactivate")
    assert r.status_code == 200, r.text
    assert r.json()["user"]["account_status"] == "active"
    # Login works again.
    r = alice_c.post(
        "/api/v1/auth/login",
        json={"email": "alice-admin@example.com", "password": DEFAULT_PASSWORD},
    )
    assert r.status_code == 200, r.text

    # Restore default policy.
    admin.put("/api/v1/admin/settings", json={"require_email_verification": True})


def test_admin_deleted_user_and_reset_access():
    bob_c, bob = make_user("bob-admin@example.com", full_name="Bob Admin Test")
    admin = admin_client()

    # Suspend requires a reason.
    r = admin.post(f"/api/v1/admin/users/{bob['id']}/suspend", json={})
    assert r.status_code == 400
    assert "reason" in r.json()["detail"].lower()
    # Suspend first, then delete (controlled delete policy).
    r = admin.post(f"/api/v1/admin/users/{bob['id']}/suspend", json={"reason": "Testing deletion flow"})
    assert r.status_code == 200, r.text
    import json as _json
    def delete_user(client, user_id, confirm_email, reason=None):
        return client.request(
            "DELETE",
            f"/api/v1/admin/users/{user_id}",
            json={"confirm_email": confirm_email, "reason": reason},
        )

    r = delete_user(admin, bob["id"], "bob-admin@example.com", "Test cleanup")
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["loans"] == 0
    assert get_db_user("bob-admin@example.com") is None
    # Wrong confirmation is rejected.
    alice_c, alice = make_user("carol-admin@example.com", full_name="Carol Admin Test")
    admin.post(f"/api/v1/admin/users/{alice['id']}/suspend", json={"reason": "x"})
    r = delete_user(admin, alice["id"], "wrong@example.com", "x")
    assert r.status_code == 400
    r = delete_user(admin, alice["id"], "carol-admin@example.com", "cleanup")
    assert r.status_code == 200
    assert get_db_user("carol-admin@example.com") is None

    # Active/pending users cannot be deleted directly.
    dave_c, dave = make_user("dave-admin@example.com", full_name="Dave Admin Test")
    r = delete_user(admin, dave["id"], "dave-admin@example.com")
    assert r.status_code == 409

                # Reset access for an active user: signs out all sessions, issues reset link.
    r = admin.post(f"/api/v1/admin/users/{dave['id']}/reset-access")
    assert r.status_code == 200, r.text
    assert "/auth/reset-password?token=" in r.json()["dev_reset_url"]
    # All sessions revoked.
    assert dave_c.get("/api/v1/auth/me").status_code == 401

def test_admin_settings_and_report():
    admin = admin_client()
    before = admin.get("/api/v1/admin/settings").json()
    assert before["registration_enabled"] is True
    assert before["require_email_verification"] is True
    assert before["maintenance_mode"] is False
    assert before["support_access_enabled"] is True
    assert before["meta"]["email_configured"] is True  # outbox transport
    assert before["meta"]["email_transport"] == "outbox"
    assert before["meta"]["is_dev"] is True

    # User APIs work before maintenance mode.
    c = new_client()
    register_user(c, "maint-u@example.com")
    login_user(c, "maint-u@example.com")
    assert c.get("/api/v1/dashboard").status_code == 200
    assert c.post("/api/v1/auth/login", json={"email": "maint-u@example.com", "password": DEFAULT_PASSWORD}).status_code == 200

    r = admin.put("/api/v1/admin/settings", json={"maintenance_mode": True, "announcement": "Maintenance window"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["maintenance_mode"] is True
    assert s["announcement"] == "Maintenance window"

    assert c.get("/api/v1/dashboard").status_code == 503
    assert c.post("/api/v1/auth/login", json={"email": "maint-u@example.com", "password": DEFAULT_PASSWORD}).status_code == 503
    assert new_client().get("/api/v1/public/config").json()["maintenance_mode"] is True
    assert admin.get("/api/v1/admin/dashboard").status_code == 200

    admin.put("/api/v1/admin/settings", json={"maintenance_mode": False})
    assert c.get("/api/v1/dashboard").status_code == 200

    # Registration disabled.
    admin.put("/api/v1/admin/settings", json={"registration_enabled": False})
    assert c.post(
        "/api/v1/auth/register",
        json={"full_name": "X User", "email": "x@example.com", "password": DEFAULT_PASSWORD, "confirm_password": DEFAULT_PASSWORD, "accept_terms": True},
    ).status_code == 403
    admin.put("/api/v1/admin/settings", json={"registration_enabled": True})

    # Platform report: user statistics only.
    rep = admin.get("/api/v1/admin/reports?year=2026").json()
    assert rep["year"] == 2026
    assert len(rep["months"]) == 12
    assert "privacy_note" in rep
    s2 = rep["summary"]
    assert all(isinstance(s2[k], int) for k in ("total_users", "active_users", "inactive_users", "verified_users", "unverified_users"))
    text = str(rep)
    assert "Rs." not in text and "balance" not in text.lower()

    # Export CSV/PDF/XLSX.
    for fmt in ("csv", "pdf", "xlsx"):
        r = admin.get("/api/v1/admin/reports/export?format=" + fmt + "&year=2026")
        assert r.status_code == 200, (fmt, r.text[:200])
        assert "attachment" in r.headers.get("content-disposition", "")
    r = admin.get("/api/v1/admin/reports/export?format=odf&year=2026")
    assert r.status_code == 400


def test_admin_audit_logs():
    admin = admin_client()
    # Generate some admin activity.
    admin.put("/api/v1/admin/settings", json={"maintenance_mode": True})
    admin.put("/api/v1/admin/settings", json={"maintenance_mode": False})
    r = admin.get("/api/v1/admin/audit-logs").json()
    assert r["total"] >= 2
    actions = {item["action"] for item in r["items"]}
    assert "admin.settings.updated" in actions
    for item in r["items"]:
        assert set(item.keys()) <= {"id", "admin_id", "admin_name", "admin_email", "action", "target_user_id", "target_email", "details", "ip_address", "created_at"}
        assert "password" not in str(item.get("details", "")).lower()
    # Filter by action.
    r2 = admin.get("/api/v1/admin/audit-logs?action=admin.settings.updated").json()
    assert r2["total"] >= 2
    assert all(item["action"] == "admin.settings.updated" for item in r2["items"])
    # Search.
    r3 = admin.get("/api/v1/admin/audit-logs?search=maintenance").json()
    assert r3["total"] >= 1


def test_support_access_consent_and_grant_flow():
    alice_c, alice = make_user("support@example.com", full_name="Support User")
    admin = admin_client()

    # Consent is off by default -> grant rejected.
    r = admin.post(
        "/api/v1/admin/support-access",
        json={"user_id": alice["id"], "reason": "Investigate a reported bug", "duration_minutes": 30},
    )
    assert r.status_code == 403, r.text
    assert "consent" in r.json()["detail"].lower()

    # User enables consent.
    r = alice_c.put("/api/v1/settings", json={"support_access_consent": True})
    assert r.status_code == 200, r.text
    assert r.json()["support_access_consent"] is True

    # Admin setting disabled -> reject.
    admin.put("/api/v1/admin/settings", json={"support_access_enabled": False})
    r = admin.post(
        "/api/v1/admin/support-access",
        json={"user_id": alice["id"], "reason": "Investigate reported bug", "duration_minutes": 10},
    )
    assert r.status_code == 403
    assert "disabled" in r.json()["detail"].lower()
    admin.put("/api/v1/admin/settings", json={"support_access_enabled": True})

    # Active grant created.
    r = admin.post(
        "/api/v1/admin/support-access",
        json={"user_id": alice["id"], "reason": "Investigate a reported bug with missing bill", "duration_minutes": 30},
    )
    assert r.status_code == 201, r.text
    grant = r.json()
    assert grant["is_active"] is True
    assert grant["state"] == "active"
    assert grant["reason"] == "Investigate a reported bug with missing bill"
    assert grant["user_email"] == "support@example.com"
    assert grant["admin_name"] == "Platform Administrator"

    # Duplicate active grant rejected.
    r = admin.post(
        "/api/v1/admin/support-access",
        json={"user_id": alice["id"], "reason": "Investigate this again", "duration_minutes": 10},
    )
    assert r.status_code == 409

    # List grants.
    r = admin.get("/api/v1/admin/support-access?active_only=true").json()
    assert r["active_count"] == 1
    assert len(r["items"]) == 1
    r = alice_c.get("/api/v1/support/grants").json()
    assert r["total"] == 1

    # Workspace view by the granting admin is read-only and scoped.
    ws = admin.get(f"/api/v1/admin/support-access/{grant['id']}/workspace?month=2026-03").json()
    assert ws["read_only"] is True
    assert ws["grant"]["id"] == grant["id"]
    assert ws["dashboard"]["month"] == "2026-03"
    assert ws["report"]["period"]["month"] == "2026-03"
    assert ws["settings"]["household_name"] == "My Household"
    # Admin can see account-level user info in report but no cross-user data.
    assert ws["report"]["period"]["user"]["id"] == alice["id"]

    # Another admin cannot use this grant.
    from app.core.security import password_hasher
    from app.models import PlatformAdmin
    from app.core.database import SessionLocal
    _db = SessionLocal()
    _db.add(PlatformAdmin(
        full_name="Second Administrator", email="admin2@example.com",
        password_hash=password_hasher.hash("Admin2#Pass2026"), is_active=True,
    ))
    _db.commit()
    _db.close()
    admin2 = new_client()
    r = admin2.post("/api/v1/admin/auth/login", json={"email": "admin2@example.com", "password": "Admin2#Pass2026"})
    assert r.status_code == 200, r.text
    sync_csrf(admin2, "hf_admin_csrf")
    r = admin2.get(f"/api/v1/admin/support-access/{grant['id']}/workspace")
    assert r.status_code == 403
    # admin2 can list the grant (auditability) but cannot use it.
    r = admin2.get("/api/v1/admin/support-access?active_only=true").json()
    assert r["total"] == 1



    # Expired/revoked grant denied.
    r = admin.post(f"/api/v1/admin/support-access/{grant['id']}/revoke")
    assert r.status_code == 200, r.text
    r = admin.get(f"/api/v1/admin/support-access/{grant['id']}/workspace")
    assert r.status_code == 403
    # User cannot access workspace endpoint (admin-only route).
    r = alice_c.get(f"/api/v1/admin/support-access/{grant['id']}/workspace")
    assert r.status_code == 401
    # Withdrawing consent revokes active grants.
    r = alice_c.put("/api/v1/settings", json={"support_access_consent": False})
    assert r.status_code == 200
    r = alice_c.get("/api/v1/support/grants").json()
    assert r["total"] == 0


def test_platform_backups_crud_and_restore():
    alice_c, alice = make_user("backup@example.com", full_name="Backup User")
    alice_c.put("/api/v1/settings", json={"opening_balance": "50000.00", "household_name": "Backup Home"})
    inc_cat = alice_c.get("/api/v1/categories").json()["income"][0]["id"]
    # create some data
    r = alice_c.post("/api/v1/income", json={"title": "Salary", "amount": "30000.00", "received_date": "2026-03-01", "income_type": "regular", "category_id": inc_cat})
    assert r.status_code == 201, r.text

    admin = admin_client()
    # Create platform backup.
    r = admin.post("/api/v1/admin/backups")
    assert r.status_code == 201, r.text
    meta = r.json()
    assert meta["scope"] == "platform"
    assert meta["filename"].endswith(".hfbak")
    counts = meta["counts"]
    assert counts["users"] >= 1
    assert counts["platform_admins"] >= 1
    assert counts["income"] >= 1
    assert "password_hash" not in str(counts).lower()

    # List backups.
    r = admin.get("/api/v1/admin/backups").json()
    assert r["total"] >= 1
    assert any(b["filename"] == meta["filename"] for b in r["items"])

    # Download.
    r = admin.get(f"/api/v1/admin/backups/{meta['filename']}/download")
    assert r.status_code == 200
    assert r.headers.get("content-disposition", "").endswith(f'filename="{meta["filename"]}"')
    assert len(r.content) > 100

    # Invalid filename / not found.
    assert admin.get("/api/v1/admin/backups/../etc/passwd.hfbak/download").status_code == 404
    assert admin.get("/api/v1/admin/backups/missing.hfbak/download").status_code == 404

    # Restore the same backup: all sessions signed out, admin must re-login.
    r = admin.post("/api/v1/admin/backups/restore", json={"filename": meta["filename"]})
    assert r.status_code == 200, r.text
    assert r.json()["requires_relogin"] is True
    assert admin.cookies.get("hf_admin_session") is None
    # The alice client cookie is also cleared (all user sessions wiped).
    assert alice_c.get("/api/v1/auth/me").status_code == 401

    # Re-login with the same admin credentials works after restore.
    admin2 = admin_client()
    assert admin2.get("/api/v1/admin/dashboard").json()["cards"]["total_users"] >= 1
    # Restored user data intact.
    alice2 = new_client()
    r = alice2.post("/api/v1/auth/login", json={"email": "backup@example.com", "password": DEFAULT_PASSWORD})
    assert r.status_code == 200
    sync_csrf(alice2)
    assert alice2.get("/api/v1/settings").json()["household_name"] == "Backup Home"
    assert alice2.get("/api/v1/settings").json()["opening_balance"] == "50000.00"
    assert alice2.get("/api/v1/income?month=2026-03").json()["total"] == 1

    # Restoring a missing file is a clean 404.
    r = admin2.post("/api/v1/admin/backups/restore", json={"filename": "missing.hfbak"})
    assert r.status_code == 404
    # Non-.hfbak names rejected.
    r = admin2.post("/api/v1/admin/backups/restore", json={"filename": "not-a-backup.txt"})
    assert r.status_code == 400


def test_dev_outbox_endpoint():
    c = new_client()
    register_user(c, "outbox@example.com", verify=False)
    r = c.get("/api/v1/dev/emails?to=outbox@example.com")
    assert r.status_code == 200
    assert r.json()["transport"] == "outbox"
    assert r.json()["total"] >= 1
    assert "verify-email" in r.json()["items"][0]["links"][0]
    # Unknown email filter returns empty.
    r2 = c.get("/api/v1/dev/emails?to=nobody@example.com")
    assert r2.status_code == 200 and r2.json()["total"] == 0
