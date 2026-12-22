"""Recursive scan of assets/raw → insert assets + targets rows. Idempotent."""

from __future__ import annotations

import hashlib
import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from ..db import connect, init_schema
from .hasher import sha256_file

log = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm"}
SUPPORTED_EXTS = IMAGE_EXTS | VIDEO_EXTS


@dataclass
class IngestSummary:
    new: int = 0
    duplicates: int = 0
    skipped: int = 0

    def __str__(self) -> str:
        return (
            f"Ingested {self.new} new, "
            f"{self.duplicates} duplicates, "
            f"{self.skipped} skipped"
        )


def _kind_for(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    return None


def _idempotency_key(content_hash: str, platform: str) -> str:
    return hashlib.sha256(f"{content_hash}:{platform}".encode()).hexdigest()


def ingest(
    raw_dir: str | Path,
    db_path: str | Path,
    platforms: Sequence[str],
) -> IngestSummary:
    """Scan raw_dir, ingest new files, return summary. Safe to re-run."""
    raw_dir = Path(raw_dir).resolve()
    raw_dir.mkdir(parents=True, exist_ok=True)

    conn = connect(db_path)
    init_schema(conn)
    summary = IngestSummary()

    try:
        for path in sorted(raw_dir.rglob("*")):
            if not path.is_file():
                continue

            kind = _kind_for(path)
            if kind is None:
                log.info("skipped %s (unsupported extension)", path)
                summary.skipped += 1
                continue

            try:
                content_hash = sha256_file(path)
            except OSError as e:
                log.error("skipped %s (unreadable: %s)", path, e)
                summary.skipped += 1
                continue

            existing = conn.execute(
                "SELECT id FROM assets WHERE content_hash = ?", (content_hash,)
            ).fetchone()
            if existing is not None:
                log.info(
                    "duplicate %s (matches asset_id=%s)", path, existing["id"]
                )
                summary.duplicates += 1
                continue

            try:
                with conn:
                    asset_id = conn.execute(
                        "INSERT INTO assets (content_hash, source_path, type) "
                        "VALUES (?, ?, ?)",
                        (content_hash, str(path), kind),
                    ).lastrowid
                    for platform in platforms:
                        conn.execute(
                            "INSERT INTO targets "
                            "(asset_id, platform, idempotency_key) "
                            "VALUES (?, ?, ?)",
                            (
                                asset_id,
                                platform,
                                _idempotency_key(content_hash, platform),
                            ),
                        )
                log.info("ingested %s (asset_id=%s, type=%s)", path, asset_id, kind)
                summary.new += 1
            except sqlite3.IntegrityError as e:
                # Race-safe fallback: UNIQUE(hash) or UNIQUE(asset_id, platform).
                # Single-process this shouldn't fire (we pre-check), but handle it.
                log.warning(
                    "integrity error for %s (treating as duplicate): %s", path, e
                )
                summary.duplicates += 1
    finally:
        conn.close()

    return summary
