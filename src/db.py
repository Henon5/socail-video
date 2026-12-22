"""SQLite connection helper, WAL pragma, schema init.

Notes:
  * WAL requires a file-backed DB — :memory: silently reports 'memory'.
  * foreign_keys is per-connection in SQLite and does NOT persist across connects.
    apply on every connect().
  * Schema is created here for ALL four tables (assets, targets, jobs, events)
    even though jobs/events aren't written until later phases — avoids a migration.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
  id            INTEGER PRIMARY KEY,
  content_hash  TEXT NOT NULL UNIQUE,
  source_path   TEXT NOT NULL,
  type          TEXT NOT NULL CHECK(type IN ('image','video')),
  status        TEXT NOT NULL DEFAULT 'ingested',
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS targets (
  id                 INTEGER PRIMARY KEY,
  asset_id           INTEGER NOT NULL REFERENCES assets(id),
  platform           TEXT NOT NULL CHECK(platform IN ('facebook','tiktok')),
  status             TEXT NOT NULL DEFAULT 'pending',
  processed_path     TEXT,
  platform_post_id   TEXT,
  idempotency_key    TEXT NOT NULL UNIQUE,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(asset_id, platform)
);

CREATE TABLE IF NOT EXISTS jobs (
  id                 INTEGER PRIMARY KEY,
  target_id          INTEGER NOT NULL REFERENCES targets(id),
  run_at             DATETIME NOT NULL,
  attempts           INTEGER NOT NULL DEFAULT 0,
  max_attempts       INTEGER NOT NULL DEFAULT 5,
  status             TEXT NOT NULL DEFAULT 'queued',
  last_error         TEXT,
  last_error_class   TEXT,
  next_run_at        DATETIME,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_jobs_due ON jobs(status, next_run_at);

CREATE TABLE IF NOT EXISTS events (
  id          INTEGER PRIMARY KEY,
  target_id   INTEGER NOT NULL REFERENCES targets(id),
  at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  kind        TEXT NOT NULL,
  detail      TEXT
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open a connection with required pragmas applied.

    Uses sqlite3's default isolation_level — `with conn:` gives
    transactional commit/rollback for inserts.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create all tables if not present. Idempotent."""
    conn.executescript(SCHEMA)
