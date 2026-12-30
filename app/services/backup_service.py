"""Encrypted, versioned backups and validated restore.

Backup file layout::

    HOMEFLOW-BACKUP\\n
    <Fernet token>

The Fernet token encrypts and authenticates a payload of::

    [4-byte big-endian header length][UTF-8 JSON header][raw SQLite database]

The header records the format version, schema version, creation time, the
author, a SHA-256 digest of the database bytes and an optional note.

The encryption key is generated on first use and kept in
``data/backup.key`` - never in source code and never inside the backup folder,
so a stolen backup file alone cannot be opened.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import struct
import uuid
from datetime import date
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.config import (
    APP_VERSION,
    BACKUP_EXTENSION,
    BACKUP_FORMAT_VERSION,
    BACKUP_MAGIC,
    SCHEMA_VERSION,
    AppPaths,
)
from app.database import Database
from app.errors import AuthenticationError, BackupError, PermissionDeniedError
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.services.settings_service import SettingsService
from app.utils.date_helpers import now_iso
from app.utils.formatters import format_datetime

REQUIRED_TABLES = {
    "users",
    "roles",
    "permissions",
    "role_permissions",
    "app_settings",
    "income_categories",
    "expense_categories",
    "income",
    "expenses",
    "expense_payments",
    "loans",
    "loan_transactions",
    "audit_logs",
}


class BackupService:
    def __init__(
        self,
        db: Database,
        settings: SettingsService,
        audit: AuditService,
        permissions: PermissionService,
        paths: AppPaths,
    ):
        self.db = db
        self.settings = settings
        self.audit = audit
        self.permissions = permissions
        self.paths = paths
        # Wired by app.context; called as verifier(user_id, password) -> bool.
        self.password_verifier = None

    # ------------------------------------------------------------------ key
    def _fernet(self) -> Fernet:
        key_path = self.paths.backup_key_path
        key_path.parent.mkdir(parents=True, exist_ok=True)
        if not key_path.exists():
            key = Fernet.generate_key()
            # Exclusive create so two processes never overwrite each other's key.
            try:
                fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(key)
            except FileExistsError:
                pass
        key = key_path.read_bytes().strip()
        try:
            return Fernet(key)
        except (ValueError, TypeError) as exc:
            raise BackupError(
                "The backup key file is missing or damaged. Existing backups cannot be opened without it."
            ) from exc

    # ------------------------------------------------------------- creation
    def _snapshot_bytes(self) -> bytes:
        temp_path = self.paths.data_dir / f"snapshot_{uuid.uuid4().hex}.db"
        try:
            self.db.backup_to(temp_path)
            return temp_path.read_bytes()
        finally:
            try:
                temp_path.unlink()
            except OSError:
                pass

    def _build_payload(self, db_bytes: bytes, author: str, note: str) -> tuple[bytes, dict]:
        header = {
            "format": "homeflow-backup",
            "version": BACKUP_FORMAT_VERSION,
            "schema_version": self.db.schema_version(),
            "app_version": APP_VERSION,
            "created_at": now_iso(),
            "created_by": author,
            "db_sha256": hashlib.sha256(db_bytes).hexdigest(),
            "db_size": len(db_bytes),
            "note": note or "",
        }
        header_bytes = json.dumps(header, sort_keys=True).encode("utf-8")
        payload = struct.pack(">I", len(header_bytes)) + header_bytes + db_bytes
        return self._fernet().encrypt(payload), header

    def _unique_path(self, prefix: str) -> Path:
        stamp = now_iso().replace("-", "").replace(":", "").replace("T", "_")[:15]
        candidate = self.paths.backups_dir / f"{prefix}-{stamp}{BACKUP_EXTENSION}"
        counter = 2
        while candidate.exists():
            candidate = self.paths.backups_dir / f"{prefix}-{stamp}-{counter}{BACKUP_EXTENSION}"
            counter += 1
        return candidate

    def _write_backup(self, db_bytes: bytes, author: str, note: str, prefix: str) -> tuple[Path, dict]:
        token, header = self._build_payload(db_bytes, author, note)
        path = self._unique_path(prefix)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(BACKUP_MAGIC + token)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path, header

    def create_backup(self, actor, note: str = "") -> Path:
        self.permissions.require(actor, "backup.create")
        db_bytes = self._snapshot_bytes()
        path, header = self._write_backup(
            db_bytes, actor.username, note, prefix="homeflow-backup"
        )
        with self.db.transaction():
            self.settings.repo.upsert("last_backup_at", now_iso(), now_iso())
            self.audit.log(
                "backup.created",
                actor_id=actor.id,
                entity_type="backup",
                new={
                    "file": path.name,
                    "size_bytes": path.stat().st_size,
                    "schema_version": header["schema_version"],
                    "note": note,
                },
            )
        return path

    # ----------------------------------------------------------- inspection
    def _decrypt_token(self, token: bytes) -> tuple[dict, bytes]:
        try:
            payload = self._fernet().decrypt(token)
        except InvalidToken as exc:
            raise BackupError(
                "This backup cannot be decrypted. The file was modified or was created with a different backup key."
            ) from exc
        if len(payload) < 4:
            raise BackupError("The backup file is damaged.")
        (header_len,) = struct.unpack(">I", payload[:4])
        if header_len <= 0 or 4 + header_len > len(payload):
            raise BackupError("The backup file is damaged.")
        try:
            header = json.loads(payload[4:4 + header_len].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackupError("The backup header is unreadable.") from exc
        db_bytes = payload[4 + header_len:]
        if not isinstance(header, dict) or header.get("format") != "homeflow-backup":
            raise BackupError("This file is not a HomeFlow backup.")
        if int(header.get("version", 0)) != BACKUP_FORMAT_VERSION:
            raise BackupError("Unsupported backup format version.")
        expected = str(header.get("db_sha256", ""))
        if hashlib.sha256(db_bytes).hexdigest() != expected:
            raise BackupError("Backup integrity check failed: the database content does not match its digest.")
        return header, db_bytes

    def inspect_backup(self, path: Path | str) -> dict:
        """Decrypt and verify a backup file, returning its header metadata."""
        path = Path(path)
        if not path.is_file():
            raise BackupError("Backup file not found.")
        raw = path.read_bytes()
        if not raw.startswith(BACKUP_MAGIC):
            raise BackupError("This file is not a HomeFlow backup.")
        header, _ = self._decrypt_token(raw[len(BACKUP_MAGIC):])
        return header

    # -------------------------------------------------------------- restore
    def _validate_candidate(self, db_bytes: bytes) -> None:
        header_len_needed = 16
        if len(db_bytes) < header_len_needed or not db_bytes.startswith(b"SQLite format 3\x00"):
            raise BackupError("The backup does not contain a valid SQLite database.")
        temp_path = self.paths.data_dir / f"restore_check_{uuid.uuid4().hex}.db"
        try:
            temp_path.write_bytes(db_bytes)
            conn = sqlite3.connect(str(temp_path))
            try:
                check = conn.execute("PRAGMA integrity_check").fetchone()
                if not check or str(check[0]).lower() != "ok":
                    raise BackupError("Backup integrity check failed: the database is corrupt.")
                tables = {
                    row[0]
                    for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                }
                missing = REQUIRED_TABLES - tables
                if missing:
                    raise BackupError("The backup is missing required application tables.")
                version_row = conn.execute("PRAGMA user_version").fetchone()
                version = int(version_row[0]) if version_row else 0
                if version > SCHEMA_VERSION:
                    raise BackupError(
                        "This backup was created by a newer version of HomeFlow and cannot be restored."
                    )
                if version < 1:
                    raise BackupError("The backup database has no HomeFlow schema version.")
                users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                if int(users) < 1:
                    raise BackupError("The backup does not contain any user accounts.")
            finally:
                conn.close()
        finally:
            try:
                temp_path.unlink()
            except OSError:
                pass

    def restore_backup(self, actor, path: Path | str, password: str) -> dict:
        self.permissions.require(actor, "backup.restore")
        if self.password_verifier is None or not self.password_verifier(actor.id, password or ""):
            raise AuthenticationError("Password confirmation failed. The backup was not restored.")
        path = Path(path)
        if not path.is_file():
            raise BackupError("Backup file not found.")
        raw = path.read_bytes()
        if not raw.startswith(BACKUP_MAGIC):
            raise BackupError("This file is not a HomeFlow backup.")
        header, db_bytes = self._decrypt_token(raw[len(BACKUP_MAGIC):])
        header_schema = int(header.get("schema_version", 0))
        if header_schema > SCHEMA_VERSION:
            raise BackupError(
                "This backup was created by a newer version of HomeFlow and cannot be restored."
            )
        self._validate_candidate(db_bytes)

        # 1. Safety backup of the current database before anything is replaced.
        try:
            current_bytes = self._snapshot_bytes()
            safety_path, _ = self._write_backup(
                current_bytes, actor.username, "Automatic safety backup before restore", prefix="pre-restore"
            )
        except BackupError:
            raise
        except Exception as exc:
            raise BackupError(f"Could not create the safety backup, so nothing was restored: {exc}") from exc

        # 2. Stage the candidate next to the live database and swap atomically.
        stage_path = self.paths.data_dir / f"restore_stage_{uuid.uuid4().hex}.db"
        stage_path.write_bytes(db_bytes)
        db_path = self.db.path
        try:
            self.db.close()
            os.replace(stage_path, db_path)
        except Exception as exc:
            try:
                stage_path.unlink()
            except OSError:
                pass
            self.db.connect()
            raise BackupError(f"The backup could not be applied: {exc}") from exc

        try:
            self.db.connect()
            self.db.migrate()
            if not self.db.integrity_check():
                raise BackupError("The restored database failed its integrity check.")
        except Exception as exc:
            # Roll back to the safety backup so the live data is never lost.
            shutil.copyfile(safety_path, db_path)
            self.db.close()
            self.db.connect()
            self.db.migrate()
            raise BackupError(
                f"Restore failed and the previous database was put back from {safety_path.name}: {exc}"
            ) from exc

        # 3. Audit in the restored database (the acting user may not exist there).
        exists = self.db.conn.execute(
            "SELECT 1 FROM users WHERE id = ?", (actor.id,)
        ).fetchone()
        with self.db.transaction():
            self.audit.log(
                "backup.restored",
                actor_id=actor.id if exists else None,
                entity_type="backup",
                new={
                    "file": path.name,
                    "safety_backup": safety_path.name,
                    "schema_version": header_schema,
                    "restored_by": actor.username,
                    "backup_created_at": header.get("created_at"),
                },
            )
        return {
            "restored_from": path,
            "safety_backup": safety_path,
            "header": header,
        }

    # ------------------------------------------------------------- listing
    def list_backups(self, actor) -> list[dict]:
        if actor is None or not (actor.can("backup.create") or actor.can("backup.restore")):
            raise PermissionDeniedError("You are not allowed to view backups.")
        items: list[dict] = []
        if self.paths.backups_dir.exists():
            for file in sorted(self.paths.backups_dir.glob(f"*{BACKUP_EXTENSION}"), reverse=True):
                stat = file.stat()
                items.append(
                    {
                        "name": file.name,
                        "path": file,
                        "size_bytes": stat.st_size,
                        "modified": format_datetime(
                            date.fromtimestamp(stat.st_mtime).isoformat()
                        ),
                        "is_safety": file.name.startswith("pre-restore-"),
                    }
                )
        return items

    def backup_status(self, actor) -> dict:
        self.permissions.require(actor, "backup.create")
        last_raw = (self.settings.get("last_backup_at", "") or "").strip()
        reminder_days = self.settings.backup_reminder_days()
        days_since = None
        if last_raw:
            try:
                last_date = date.fromisoformat(last_raw[:10])
                days_since = (date.today() - last_date).days
            except ValueError:
                days_since = None
        due = reminder_days > 0 and (days_since is None or days_since >= reminder_days)
        return {
            "last_backup_at": last_raw,
            "days_since": days_since,
            "reminder_days": reminder_days,
            "reminder_due": due,
        }
