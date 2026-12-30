"""FastAPI application entry point for HomeFlow (multi-user, multi-tenant).

Run from the fastapi_backend directory:
    python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import models  # noqa: F401  (register all models on Base.metadata)
from app.api.v1.router import api_v1_router
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.services.bootstrap import bootstrap
from app.services.settings_store import get_platform_settings

logger = logging.getLogger("homeflow")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Production deployments use Alembic migrations (`alembic upgrade head`).
    # Development/test convenience: make sure tables exist before bootstrapping.
    if not settings.is_production:
        Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        bootstrap(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="HomeFlow API",
    description="HomeFlow - Multi-user home expense manager API (React + FastAPI + MySQL)",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"
    )
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.is_production or settings.COOKIE_SECURE:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


@app.middleware("http")
async def origin_check_middleware(request: Request, call_next):
    """Reject cross-site state-changing requests from unexpected origins."""
    if request.method.upper() in UNSAFE_METHODS:
        origin = request.headers.get("origin")
        if origin:
            normalized = origin.strip().rstrip("/").lower()
            allowed = {o.rstrip("/").lower() for o in settings.allowed_origins}
            if normalized not in allowed:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Request origin is not allowed."},
                )
    return await call_next(request)


def _maintenance_exempt(path: str) -> bool:
    if path.startswith("/api/v1/public/") or path.startswith("/api/v1/admin/"):
        return True
    if path in ("/", "/health", "/docs", "/redoc", "/openapi.json"):
        return True
    return False


@app.middleware("http")
async def maintenance_mode_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/v1/") and not _maintenance_exempt(path):
        enabled = False
        try:
            db = SessionLocal()
            try:
                enabled = bool(get_platform_settings(db).get("maintenance_mode", False))
            finally:
                db.close()
        except Exception:
            # Database not ready yet (e.g. migrations running): let /health report it.
            enabled = False
        if enabled:
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "HomeFlow is temporarily unavailable for scheduled maintenance. Please try again shortly.",
                    "code": "MAINTENANCE_MODE",
                },
                headers={"Retry-After": "300"},
            )
    return await call_next(request)


# CORS is added last so it runs first (handles preflight before origin checks).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
    expose_headers=["Content-Disposition"],
)

app.include_router(api_v1_router, prefix="/api/v1")


@app.get("/")
def root():
    return {
        "message": "HomeFlow API is running",
        "version": "2.0.0",
        "status": "operational",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
def health_check():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        db_status = "disconnected"
    backend = "sqlite" if settings.DATABASE_URL.startswith("sqlite") else "mysql"
    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "database": db_status,
        "database_backend": backend,
        "environment": settings.APP_ENV,
    }


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    first = errors[0] if errors else {}
    loc = ".".join(str(x) for x in first.get("loc", []) if x not in ("body", "query", "path"))
    msg = first.get("msg", "Invalid request")
    if msg.startswith("Value error, "):
        msg = msg[len("Value error, "):]
    detail = f"{loc}: {msg}" if loc else msg
    return JSONResponse(
        status_code=422,
        content={
            "detail": detail,
            "errors": [
                {k: str(v) for k, v in e.items() if k in ("loc", "msg", "type")}
                for e in errors
            ],
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Never leak stack traces / secrets to clients. Log server-side only.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected error occurred. Please try again."},
    )
