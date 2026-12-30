"""Dashboard, monthly/annual reports, exports and monthly history (tenant-scoped)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, get_auth
from app.services.calc import (
    build_annual_report,
    build_dashboard,
    build_monthly_report,
    list_history_months,
)
from app.services.common import current_month, current_year, month_bounds
from app.services.exports import export_annual_report, export_monthly_report
from app.services.settings_store import get_user_settings

router = APIRouter(tags=["reports"])


@router.get("/dashboard")
def dashboard(
    month: str | None = None,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    us = get_user_settings(db, auth.user.id)
    month = month or current_month(us.get("timezone"))
    month_bounds(month)
    return build_dashboard(db, auth.user.id, month, us)


@router.get("/reports/monthly")
def monthly_report(
    month: str | None = None,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    us = get_user_settings(db, auth.user.id)
    month = month or current_month(us.get("timezone"))
    month_bounds(month)
    return build_monthly_report(db, auth.user, month, us)


@router.get("/reports/annual")
def annual_report(
    year: int | None = Query(default=None, ge=2000, le=2100),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    us = get_user_settings(db, auth.user.id)
    year = year or current_year(us.get("timezone"))
    return build_annual_report(db, auth.user, year, us.get("timezone"))


@router.get("/reports/export")
def export_report(
    format: str = Query(default="pdf"),
    scope: str = Query(default="monthly"),
    month: str | None = None,
    year: int | None = Query(default=None, ge=2000, le=2100),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    fmt = (format or "").lower()
    if fmt not in ("pdf", "xlsx", "csv"):
        raise HTTPException(status_code=400, detail="Unsupported export format. Use pdf, xlsx or csv.")
    if scope not in ("monthly", "annual"):
        raise HTTPException(status_code=400, detail="Unsupported report scope. Use monthly or annual.")
    us = get_user_settings(db, auth.user.id)
    if scope == "monthly":
        month = month or current_month(us.get("timezone"))
        month_bounds(month)
        report = build_monthly_report(db, auth.user, month, us)
        content, media_type, filename = export_monthly_report(report, fmt)
    else:
        year = year or current_year(us.get("timezone"))
        report = build_annual_report(db, auth.user, year, us.get("timezone"))
        content, media_type, filename = export_annual_report(report, fmt)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/history/months")
def history_months(
    year: int | None = Query(default=None, ge=2000, le=2100),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    us = get_user_settings(db, auth.user.id)
    return list_history_months(db, auth.user.id, us, year)
