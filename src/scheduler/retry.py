"""Exponential backoff with jitter."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone


def next_run_at(attempts: int, *, base_sec: int = 30, jitter_sec: int = 30) -> datetime:
    """attempts=0 → base, 1 → 2*base, 2 → 4*base, ... plus jitter. UTC."""
    delay = base_sec * (2 ** attempts) + random.uniform(0, jitter_sec)
    return datetime.now(timezone.utc) + timedelta(seconds=delay)
