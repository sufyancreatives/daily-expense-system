"""Small in-memory sliding-window rate limiter (single-process deployments).

Use a shared store such as Redis if you run multiple API workers.
"""

from __future__ import annotations

import threading
import time

from fastapi import HTTPException

_lock = threading.Lock()
_hits: dict[str, list[float]] = {}


def check_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    now = time.monotonic()
    cutoff = now - window_seconds
    with _lock:
        entries = [t for t in _hits.get(key, []) if t > cutoff]
        if len(entries) >= limit:
            _hits[key] = entries
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a few minutes and try again.",
            )
        entries.append(now)
        _hits[key] = entries


def reset_rate_limit(key: str) -> None:
    with _lock:
        _hits.pop(key, None)


def clear_all_rate_limits() -> None:
    """Test helper."""
    with _lock:
        _hits.clear()
