"""Development-only helpers.

The mail outbox inspector is only available when APP_ENV is a development/test
environment AND the active email transport is the local JSON outbox. In
production (or when SMTP is configured) this endpoint returns 404.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from app.core.config import settings
from app.services.email import email_transport

router = APIRouter(prefix="/dev", tags=["dev"])


def _outbox_enabled() -> bool:
    return settings.is_dev and email_transport() == "outbox"


@router.get("/emails")
def list_outbox_emails(
    to: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
):
    if not _outbox_enabled():
        raise HTTPException(status_code=404, detail="Not found.")
    directory = Path(settings.OUTBOX_DIR)
    if not directory.is_dir():
        return {"transport": "outbox", "items": [], "total": 0}
    files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    items = []
    wanted = (to or "").strip().lower()
    for path in files:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if wanted and str(record.get("to") or "").lower() != wanted:
            continue
        record["file"] = path.name
        items.append(record)
        if len(items) >= limit:
            break
    return {"transport": "outbox", "items": items, "total": len(items)}
