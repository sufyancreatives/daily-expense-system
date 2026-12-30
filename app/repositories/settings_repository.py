"""Key/value application settings queries."""
from __future__ import annotations

from app.database import Database


class SettingsRepository:
    def __init__(self, db: Database):
        self.db = db

    def all(self) -> dict[str, str]:
        rows = self.db.conn.execute("SELECT setting_key, setting_value FROM app_settings").fetchall()
        return {row["setting_key"]: row["setting_value"] for row in rows}

    def get(self, key: str) -> str | None:
        row = self.db.conn.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key = ?", (key,)
        ).fetchone()
        return row["setting_value"] if row else None

    def upsert(self, key: str, value: str, at: str) -> None:
        self.db.conn.execute(
            """
            INSERT INTO app_settings (setting_key, setting_value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                setting_value = excluded.setting_value,
                updated_at = excluded.updated_at
            """,
            (key, str(value), at),
        )
