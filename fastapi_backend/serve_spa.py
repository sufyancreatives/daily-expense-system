"""SPA wrapper for HomeFlow.

Serves the built React frontend (frontend/dist) on the SAME origin as the
FastAPI API so cookie/session CSRF auth keeps working without cross-origin
changes. Existing files are NOT modified; this only adds routes.

Run from fastapi_backend:
    uvicorn serve_spa:app --host 0.0.0.0 --port $PORT
"""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from main import app  # noqa: E402  (HomeFlow FastAPI app; routes registered first)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
INDEX = FRONTEND_DIST / "index.html"


def _spa_fallback(full_path: str):
    # API/docs/health routes are registered in main.py BEFORE this file loads,
    # so they take precedence. Everything else falls back to index.html.
    if (
        full_path.startswith("api/")
        or full_path in {"docs", "redoc", "openapi.json", "health", "favicon.ico"}
    ):
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(str(INDEX))


if FRONTEND_DIST.is_dir() and INDEX.is_file():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        return _spa_fallback(full_path)
else:

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_not_built(full_path: str):
        raise HTTPException(
            status_code=503,
            detail="Frontend not built. Run `npm run build --prefix ../frontend` first.",
        )
