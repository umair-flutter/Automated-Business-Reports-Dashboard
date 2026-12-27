"""Tiny in-process sliding-window rate limiter.

Good enough for the single API instance this app runs as (the scheduler also
requires one instance). Protects login/signup/password-reset from brute force
and caps "Ask your data" so one user cannot run up the AI bill.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

_lock = threading.Lock()
_hits: dict[str, deque[float]] = defaultdict(deque)


def _prune(q: deque[float], window: float, now: float) -> None:
    while q and q[0] <= now - window:
        q.popleft()


def check(key: str, limit: int, window_s: float, *, record: bool = True) -> None:
    """Raise 429 if `key` already has `limit` hits inside the window; otherwise record one hit."""
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        _prune(q, window_s, now)
        if len(q) >= limit:
            retry = int(q[0] + window_s - now) + 1
            raise HTTPException(429, f"Too many attempts — try again in {retry // 60 + 1} minute(s)",
                                headers={"Retry-After": str(retry)})
        if record:
            q.append(now)


def hit(key: str) -> None:
    with _lock:
        _hits[key].append(time.monotonic())


def clear(key: str) -> None:
    with _lock:
        _hits.pop(key, None)


def reset_all() -> None:
    """Used by tests."""
    with _lock:
        _hits.clear()
