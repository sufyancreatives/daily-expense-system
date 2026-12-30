"""Encrypted backup and validated restore tests."""
from __future__ import annotations

import hashlib
import json
import struct
from datetime import date, timedelta

import pytest
from cryptography.fernet import Fernet

from app.config import BACKUP_MAGIC, SCHEMA_VERSION
from app.errors import AuthenticationError, BackupError, PermissionDeniedError
from app.utils.date_helpers import Period
from conftest import (
    ACCOUNTANT_PASSWORD,
    ADMIN_PASSWORD,
    VIEWER_PASSWORD,
    add_income,
    make_user,
    switch_login,
)

DEC = Period.for_month("2026-12")


def test_backup_is_encrypted_and_versioned(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    add_income(ctx, admin, title="Secret salary marker", amount=40000, date="2026-12-01")

    path = ctx.backup.create_backup(admin, "unit test backup")
    raw = path.read_bytes()

    assert path.parent == ctx.paths.backups_dir
    assert path.suffix == ".hfbak"
    assert raw.startswith(BACKUP_MAGIC)
    # Nothing sensitive is readable in the encrypted file
    assert b"SQLite format 3" not in raw
    assert b"Secret salary marker" not in raw
    assert b"admin" not in raw[len(BACKUP_MAGIC):]

    header = ctx.backup.inspect_backup(path)
    assert header["format"] == "homeflow-backup"
    assert header["version"] == 1
    assert header["schema_version"] == SCHEMA_VERSION
    assert header["created_by"] == "admin"
    assert header["note"] == "unit test backup"
    assert len(header["db_sha256"]) == 64

    # The key lives outside the backup folder and outside source code
    assert ctx.paths.backup_key_path.exists()
    assert ctx.paths.backup_key_path.parent == ctx.paths.data_dir
    assert ctx.paths.backup_key_path.parent != ctx.paths.backups_dir

    status = ctx.backup.backup_status(admin)
    assert status["days_since"] == 0 and status["reminder_due"] is False
    assert status["last_backup_at"]

    logs = ctx.repos["audit"].list(limit=20)
    assert any(log.action == "backup.created" and path.name in (log.new_values or "") for log in logs)
    assert ctx.backup.list_backups(admin)[0]["name"] == path.name


def test_restore_roundtrip_creates_safety_backup(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    add_income(ctx, admin, title="Original salary", amount=40000, date="2026-12-01")
    backup_path = ctx.backup.create_backup(admin)

    add_income(ctx, admin, title="After backup", amount=5000, date="2026-12-10")
    assert ctx.dashboard.get_overview(admin, DEC)["income_total"] == 45000.0

    result = ctx.backup.restore_backup(admin, backup_path, ADMIN_PASSWORD)
    safety = result["safety_backup"]
    assert safety.exists() and safety.name.startswith("pre-restore-")
    assert safety.parent == ctx.paths.backups_dir
    assert ctx.backup.inspect_backup(safety)["note"] == "Automatic safety backup before restore"

    # Data is back to the moment of the backup, and the restored DB is usable
    assert ctx.dashboard.get_overview(admin, DEC)["income_total"] == 40000.0
    assert [r.title for r in ctx.income.list_income(admin, DEC)] == ["Original salary"]
    assert ctx.db.integrity_check()
    actions = [log.action for log in ctx.repos["audit"].list(limit=20)]
    assert "backup.restored" in actions

    # The safety backup holds the pre-restore state and can itself be restored
    ctx.backup.restore_backup(admin, safety, ADMIN_PASSWORD)
    assert ctx.dashboard.get_overview(admin, DEC)["income_total"] == 45000.0

    ctx.auth.logout()
    assert ctx.auth.login("admin", ADMIN_PASSWORD).username == "admin"


def test_restore_requires_permission_and_password(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    add_income(ctx, admin, title="Original salary", amount=40000, date="2026-12-01")
    backup_path = ctx.backup.create_backup(admin)

    # Wrong password: nothing changes
    with pytest.raises(AuthenticationError):
        ctx.backup.restore_backup(admin, backup_path, "Wrong#Pass9999")

    add_income(ctx, admin, title="After backup", amount=5000, date="2026-12-10")
    assert ctx.dashboard.get_overview(admin, DEC)["income_total"] == 45000.0

    make_user(ctx, admin, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    make_user(ctx, admin, "viewer", "Viewer", VIEWER_PASSWORD)
    acct = switch_login(ctx, "acct", ACCOUNTANT_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        ctx.backup.restore_backup(acct, backup_path, ACCOUNTANT_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        ctx.backup.create_backup(acct)
    viewer = switch_login(ctx, "viewer", VIEWER_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        ctx.backup.create_backup(viewer)

    switch_login(ctx, "admin", ADMIN_PASSWORD)
    assert ctx.dashboard.get_overview(admin, DEC)["income_total"] == 45000.0


def test_tampered_and_invalid_backups_are_rejected(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    add_income(ctx, admin, title="Original salary", amount=40000, date="2026-12-01")
    backup_path = ctx.backup.create_backup(admin)
    add_income(ctx, admin, title="Keep me", amount=5000, date="2026-12-10")

    raw = bytearray(backup_path.read_bytes())
    raw[-1] ^= 0x01
    tampered = ctx.paths.backups_dir / "tampered.hfbak"
    tampered.write_bytes(bytes(raw))
    with pytest.raises(BackupError):
        ctx.backup.inspect_backup(tampered)
    with pytest.raises(BackupError):
        ctx.backup.restore_backup(admin, tampered, ADMIN_PASSWORD)

    # Random bytes behind the magic header
    garbage = ctx.paths.backups_dir / "garbage.hfbak"
    garbage.write_bytes(BACKUP_MAGIC + b"this is not a fernet token")
    with pytest.raises(BackupError):
        ctx.backup.restore_backup(admin, garbage, ADMIN_PASSWORD)

    # Valid Fernet token from a different key
    foreign = Fernet(Fernet.generate_key())
    foreign_file = ctx.paths.backups_dir / "foreign.hfbak"
    foreign_file.write_bytes(BACKUP_MAGIC + foreign.encrypt(b"payload"))
    with pytest.raises(BackupError):
        ctx.backup.restore_backup(admin, foreign_file, ADMIN_PASSWORD)

    # Authenticated payload whose "database" is not SQLite at all
    token, _header = ctx.backup._build_payload(b"not a database", "admin", "bad payload")
    fake = ctx.paths.backups_dir / "fake.hfbak"
    fake.write_bytes(BACKUP_MAGIC + token)
    with pytest.raises(BackupError):
        ctx.backup.restore_backup(admin, fake, ADMIN_PASSWORD)

    # A plain non-backup file
    plain = ctx.paths.backups_dir / "plain.hfbak"
    plain.write_bytes(b"hello world")
    with pytest.raises(BackupError):
        ctx.backup.restore_backup(admin, plain, ADMIN_PASSWORD)

    # Missing file
    with pytest.raises(BackupError):
        ctx.backup.restore_backup(admin, ctx.paths.backups_dir / "missing.hfbak", ADMIN_PASSWORD)

    # In every failure case the live data is untouched
    assert ctx.dashboard.get_overview(admin, DEC)["income_total"] == 45000.0
    assert ctx.db.integrity_check()


def test_backup_from_newer_schema_is_rejected(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    add_income(ctx, admin, title="Original salary", amount=40000, date="2026-12-01")
    db_bytes = ctx.backup._snapshot_bytes()
    header = {
        "format": "homeflow-backup",
        "version": 1,
        "schema_version": SCHEMA_VERSION + 5,
        "app_version": "9.9.9",
        "created_at": "2027-01-01T00:00:00",
        "created_by": "future",
        "db_sha256": hashlib.sha256(db_bytes).hexdigest(),
        "db_size": len(db_bytes),
        "note": "from the future",
    }
    header_bytes = json.dumps(header).encode("utf-8")
    token = ctx.backup._fernet().encrypt(struct.pack(">I", len(header_bytes)) + header_bytes + db_bytes)
    future = ctx.paths.backups_dir / "future.hfbak"
    future.write_bytes(BACKUP_MAGIC + token)

    with pytest.raises(BackupError) as err:
        ctx.backup.restore_backup(admin, future, ADMIN_PASSWORD)
    assert "newer version" in str(err.value).lower()
    assert ctx.dashboard.get_overview(admin, DEC)["income_total"] == 40000.0


def test_backup_reminder_setting(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    old = (date.today() - timedelta(days=10)).isoformat() + "T09:00:00"
    ctx.settings.set_internal("last_backup_at", old)
    status = ctx.backup.backup_status(admin)
    assert status["days_since"] == 10
    assert status["reminder_due"] is True  # default reminder after 7 days

    ctx.backup.create_backup(admin)
    status = ctx.backup.backup_status(admin)
    assert status["reminder_due"] is False and status["days_since"] == 0

    ctx.backup.create_backup(admin, "second backup in same session")
    names = [item["name"] for item in ctx.backup.list_backups(admin)]
    assert len(names) == 2 and len(set(names)) == 2
