"""Audit logging service.

Callers pass only non-sensitive values. Passwords and hashes must never be
included in ``old``/``new`` payloads.
"""
from __future__ import annotations

import json
from typing import Any

from app.database import Database
from app.models.audit import AuditLog
from app.repositories.audit_repository import AuditRepository
from app.services.permission_service import PermissionService
from app.utils.date_helpers import now_iso


class AuditService:
    def __init__(self, db: Database, repo: AuditRepository, permissions: PermissionService):
        self.db = db
        self.repo = repo
        self.permissions = permissions

    def log(
        self,
        action: str,
        *,
        actor_id: int | None = None,
        entity_type: str | None = None,
        entity_id: int | None = None,
        old: dict[str, Any] | None = None,
        new: dict[str, Any] | None = None,
    ) -> int:
        """Append an audit entry. Joins the caller's transaction when present."""
        old_json = json.dumps(old, sort_keys=True, default=str) if old is not None else None
        new_json = json.dumps(new, sort_keys=True, default=str) if new is not None else None
        return self.repo.insert(
            user_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            old_values=old_json,
            new_values=new_json,
            created_at=now_iso(),
        )

    def list_logs(
        self,
        actor,
        search: str | None = None,
        limit: int = 300,
        user_id: int | None = None,
    ) -> list[AuditLog]:
        self.permissions.require(actor, "audit_logs.view")
        return self.repo.list(search=search, limit=limit, user_id=user_id)
