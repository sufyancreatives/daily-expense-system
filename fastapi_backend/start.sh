#!/usr/bin/env bash
# Start script for Render free web service (full-stack: frontend + FastAPI, same origin).
# Builds the React frontend, then runs FastAPI via serve_spa which serves frontend/dist + API.
set -euo pipefail

echo "==> Installing backend dependencies"
pip install -r requirements.txt

echo "==> Building frontend"
cd ../frontend
npm ci
npm run build
cd ../fastapi_backend

echo "==> Running Alembic migrations (production-safe; skipped if already current)"
alembic upgrade head || true

echo "==> Starting HomeFlow API + SPA on port ${PORT:-8000}"
exec uvicorn serve_spa:app --host 0.0.0.0 --port "${PORT:-8000}"
