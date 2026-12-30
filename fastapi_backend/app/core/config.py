"""Application settings loaded from environment / .env file.

Production target: MySQL 8.0+ (InnoDB, utf8mb4). No SQLite fallback is provided.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # General
    APP_ENV: str = "development"
    PROJECT_NAME: str = "HomeFlow API"
    API_V1_STR: str = "/api/v1"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    FRONTEND_URL: str = "http://localhost:5173"

    # Database. Production: mysql+pymysql://user:pass@host:3306/home_expense_db?charset=utf8mb4
    DATABASE_URL: str = "mysql+pymysql://homeflow:homeflow@127.0.0.1:3306/home_expense_db?charset=utf8mb4"

    # Security
    SECRET_KEY: str = "change-this-secret-in-production-please-32-chars-min"
    COOKIE_SECURE: bool = False

    SESSION_COOKIE_NAME: str = "hf_session"
    CSRF_COOKIE_NAME: str = "hf_csrf"
    ADMIN_SESSION_COOKIE_NAME: str = "hf_admin_session"
    ADMIN_CSRF_COOKIE_NAME: str = "hf_admin_csrf"

    # CORS (comma separated or JSON list)
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Platform super admin (created only when platform_admins is empty)
    SUPER_ADMIN_EMAIL: str = "admin@homeflow.app"
    SUPER_ADMIN_NAME: str = "Platform Administrator"
    SUPER_ADMIN_PASSWORD: str = "Strong#Pass2026"

    # Argon2id tuning (tests may lower these)
    ARGON2_TIME_COST: int = 3
    ARGON2_MEMORY_COST: int = 65536
    ARGON2_PARALLELISM: int = 4

    # Storage
    BACKUP_DIR: str = str(BASE_DIR / "backups")
    OUTBOX_DIR: str = str(BASE_DIR / "mail_outbox")

    # Email. EMAIL_TRANSPORT: auto | smtp | outbox | disabled
    #   auto: smtp when SMTP_HOST is set; outbox in development/test; otherwise unconfigured.
    #   outbox is a local development/test transport that writes emails as JSON files.
    EMAIL_TRANSPORT: str = "auto"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM: str | None = None
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    EMAIL_FROM_NAME: str = "HomeFlow"

    @property
    def cors_origins(self) -> list[str]:
        raw = (self.CORS_ORIGINS or "").strip()
        if not raw:
            return []
        if raw.startswith("["):
            import json

            try:
                return [str(x).strip().rstrip("/") for x in json.loads(raw)]
            except Exception:
                pass
        return [part.strip().rstrip("/") for part in raw.split(",") if part.strip()]

    @property
    def allowed_origins(self) -> list[str]:
        origins = list(self.cors_origins)
        front = (self.FRONTEND_URL or "").strip().rstrip("/")
        if front and front not in origins:
            origins.append(front)
        return origins

    @property
    def app_env(self) -> str:
        return (self.APP_ENV or "development").strip().lower()

    @property
    def is_dev(self) -> bool:
        return self.app_env in ("development", "dev", "test", "testing")

    @property
    def is_production(self) -> bool:
        return self.app_env in ("production", "prod")


settings = Settings()
