"""FastAPI v1 API package - exposes the router."""

from __future__ import annotations

api_v1_router = __import__("app.api.v1.router", fromlist=["api_v1_router"]).api_v1_router
