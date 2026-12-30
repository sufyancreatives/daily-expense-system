"""User workspace backups: encrypted export, download and restore of the caller's own data."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, client_ip, get_auth
from app.core.rate_limit import check_rate_limit
from app.schemas import UserBackupRestoreRequest
from app.services.audit import log_audit
from app.services.backup import (
    BackupError,
    create_user_backup,
    list_user_backups,
    read_user_backup_file,
    restore_user_backup,
)

router = APIRouter(prefix="/backups", tags=["backups"])


@router.get("")
def list_backups(auth: AuthContext = Depends(get_auth)):
    items = list_user_backups(auth.user.id)
    return {"items": items, "total": len(items)}


@router.post("", status_code=201)
def create_backup(
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    check_rate_limit(f"user-backup-create:{auth.user.id}", 10, 3600)
    meta = create_user_backup(db, auth.user.id)
    log_audit(
        db,
        auth.user.id,
        "backup.created",
        "backup",
        None,
        new={"filename": meta["filename"], "scope": "user"},
        ip_address=client_ip(request),
    )
    db.commit()
    return meta


@router.get("/{filename}/download")
def download_backup(
    filename: str,
    auth: AuthContext = Depends(get_auth),
):
    try:
        content = read_user_backup_file(auth.user.id, filename)
    except BackupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/restore")
def restore_backup(
    payload: UserBackupRestoreRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    check_rate_limit(f"user-backup-restore:{auth.user.id}", 10, 3600)
    try:
        result = restore_user_backup(db, auth.user.id, payload.filename)
    except BackupError as exc:
        message = str(exc)
        status_code = 404 if "not found" in message.lower() else 400
        raise HTTPException(status_code=status_code, detail=message)
    log_audit(
        db,
        auth.user.id,
        "backup.restored",
        "backup",
        None,
        new={"filename": payload.filename, "scope": "user", "counts": result.get("counts")},
        ip_address=client_ip(request),
    )
    db.commit()
    return {
        "message": "Workspace backup restored. Your categories, records and settings were replaced with the backup content.",
        **result,
    }
