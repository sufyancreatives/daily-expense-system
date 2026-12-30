"""Audit log entry model."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AuditLog:
    id: int
    user_id: int | None
    username: str
    action: str
    entity_type: str | None
    entity_id: int | None
    old_values: str | None
    new_values: str | None
    created_at: str
