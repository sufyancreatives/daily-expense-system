"""Convenience launcher: runs the FastAPI backend from the backend directory.

Usage: python run_dev.py
Equivalent to: python -m uvicorn main:app --host 127.0.0.1 --port 8000
"""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import uvicorn  # noqa: E402

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("main:app", host=host, port=port, log_level="info")
