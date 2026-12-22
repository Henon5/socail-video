"""Schedule processed targets, run due jobs, handle retries."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from ..config import Config
from ..db import connect
from ..publish.base import Publisher
from .retry import next_run_at
from .state import transition

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def schedule_pending(cfg: Config) -> int:
    """Move processed → queued by inserting a job row. Returns newly-scheduled count."""
    conn = connect(cfg.db_path)
    scheduled = 0
    try:
        rows = conn.execute(
            "SELECT t.id AS tid FROM targets t "
            "LEFT JOIN jobs j ON j.target_id = t.id AND j.status IN ('queued','running') "
            "WHERE t.status = 'processed' AND j.id IS NULL"
        ).fetchall()
        for r in rows:
            with conn:
                conn.execute(
                    "INSERT INTO jobs (target_id, run_at, status) VALUES (?, ?, 'queued')",
                    (r["tid"], _now_iso()),
                )
                transition(conn, r["tid"], "queued")
            scheduled += 1
    finally:
        conn.close()
    return scheduled


def run_due_jobs(cfg: Config, publishers: dict[str, Publisher]) -> tuple[int, int]:
    """Pick up due queued jobs, publish, update state. Returns (published, failed)."""
    conn = connect(cfg.db_path)
    published = failed = 0

    try:
        now = _now_iso()
        rows = conn.execute(
            "SELECT j.id AS jid, j.attempts, t.id AS tid, t.platform, "
            "       t.processed_path, a.content_hash "
            "FROM jobs j "
            "JOIN targets t ON t.id = j.target_id "
            "JOIN assets a ON a.id = t.asset_id "
            "WHERE j.status = 'queued' AND j.run_at <= ? "
            "ORDER BY j.run_at",
            (now,),
        ).fetchall()

        for r in rows:
            jid, tid, platform = r["jid"], r["tid"], r["platform"]
            attempts = r["attempts"]
            processed_path = r["processed_path"]
            publisher = publishers.get(platform)
            if publisher is None:
                log.error("no publisher configured for %s", platform)
                with conn:
                    conn.execute(
                        "UPDATE jobs SET status='dead', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (jid,),
                    )
                failed += 1
                continue

            with conn:
                conn.execute(
                    "UPDATE jobs SET status='running', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (jid,),
                )
                if attempts == 0:
                    transition(conn, tid, "publishing")

            # Fetch caption from config (v1: template only, no per-asset metadata)
            caption_template = cfg.captions.get(platform, {}).get("default", "") \
                if isinstance(cfg.captions.get(platform), dict) else ""
            caption = caption_template.replace("{caption}", "").replace("{tags}", "").strip()

            idemp_key = conn.execute(
                "SELECT idempotency_key FROM targets WHERE id=?", (tid,)
            ).fetchone()["idempotency_key"]

            result = publisher.publish(
                processed_path, caption=caption, idempotency_key=idemp_key,
            )

            if result.ok:
                with conn:
                    transition(conn, tid, "published", platform_post_id=result.platform_post_id)
                    conn.execute(
                        "UPDATE jobs SET status='done', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (jid,),
                    )
                    conn.execute(
                        "INSERT INTO events (target_id, kind, detail) VALUES (?, 'published', ?)",
                        (tid, f"post_id={result.platform_post_id}"),
                    )
                published += 1
                log.info("published target %s → %s post_id=%s", tid, platform, result.platform_post_id)
            else:
                new_attempts = attempts + 1
                if result.retryable and new_attempts < MAX_ATTEMPTS:
                    next_at = next_run_at(attempts).isoformat(timespec="seconds")
                    with conn:
                        transition(conn, tid, "failed_retryable", error=result.error_message)
                        conn.execute(
                            "UPDATE jobs SET status='queued', attempts=?, "
                            "last_error=?, last_error_class=?, run_at=?, "
                            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
                            (new_attempts, result.error_message, result.error_class, next_at, jid),
                        )
                        conn.execute(
                            "INSERT INTO events (target_id, kind, detail) VALUES (?, 'retry', ?)",
                            (tid, f"attempt={new_attempts} class={result.error_class}"),
                        )
                    log.warning("retry target %s (%s) attempt %s: %s",
                                tid, platform, new_attempts, result.error_message)
                else:
                    with conn:
                        transition(conn, tid, "dead", error=result.error_message)
                        conn.execute(
                            "UPDATE jobs SET status='dead', attempts=?, "
                            "last_error=?, last_error_class=?, "
                            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
                            (new_attempts, result.error_message, result.error_class, jid),
                        )
                        conn.execute(
                            "INSERT INTO events (target_id, kind, detail) VALUES (?, 'dead', ?)",
                            (tid, f"class={result.error_class} attempt={new_attempts}"),
                        )
                    failed += 1
                    log.error("dead target %s (%s) after %s attempts: %s",
                              tid, platform, new_attempts, result.error_message)
    finally:
        conn.close()

    return published, failed
