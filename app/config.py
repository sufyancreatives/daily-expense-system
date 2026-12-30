"""Application-wide configuration and filesystem layout.

Paths are derived from the project root so the application can run from any
working directory. The database, backups, exports and the backup key all live
inside the project folder (or a folder supplied explicitly, e.g. by tests).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "HomeFlow"
APP_TITLE = "HomeFlow - Home Expense Manager"
ORG_NAME = "HomeFlow"
APP_VERSION = "1.0.0"

DEFAULT_CURRENCY = "PKR"
CURRENCY_SYMBOL = "Rs."
SUPPORTED_CURRENCIES = {"PKR": "Rs."}
SCHEMA_VERSION = 1

BACKUP_FORMAT_VERSION = 1
BACKUP_MAGIC = b"HOMEFLOW-BACKUP\n"
BACKUP_EXTENSION = ".hfbak"

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class AppPaths:
    """Resolved filesystem locations used by the application."""

    root: Path
    data_dir: Path
    db_path: Path
    backups_dir: Path
    exports_dir: Path
    pdf_dir: Path
    excel_dir: Path
    backup_key_path: Path

    def ensure(self) -> "AppPaths":
        for directory in (
            self.data_dir,
            self.backups_dir,
            self.exports_dir,
            self.pdf_dir,
            self.excel_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        return self


def build_paths(root: Path | str | None = None) -> AppPaths:
    """Create the folder layout relative to ``root`` (or an env override)."""
    if root is None:
        env_root = os.environ.get("HOMEFLOW_HOME")
        root_path = Path(env_root) if env_root else PROJECT_ROOT
    else:
        root_path = Path(root)
    root_path = root_path.resolve()
    data_dir = root_path / "data"
    exports_dir = root_path / "exports"
    paths = AppPaths(
        root=root_path,
        data_dir=data_dir,
        db_path=data_dir / "home_expenses.db",
        backups_dir=root_path / "backups",
        exports_dir=exports_dir,
        pdf_dir=exports_dir / "pdf",
        excel_dir=exports_dir / "excel",
        backup_key_path=data_dir / "backup.key",
    )
    return paths.ensure()
