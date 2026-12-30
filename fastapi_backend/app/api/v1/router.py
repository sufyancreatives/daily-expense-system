"""Aggregates all /api/v1 routers."""

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    admin_auth,
    auth,
    backups,
    categories,
    dev,
    expenses,
    income,
    loans,
    public,
    reports,
    settings as settings_routes,
)

api_v1_router = APIRouter()
api_v1_router.include_router(public.router)
api_v1_router.include_router(dev.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(admin_auth.router)
api_v1_router.include_router(admin.router)
api_v1_router.include_router(categories.router)
api_v1_router.include_router(income.router)
api_v1_router.include_router(expenses.router)
api_v1_router.include_router(loans.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(settings_routes.router)
api_v1_router.include_router(backups.router)
