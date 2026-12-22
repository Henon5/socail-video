"""Guarded state transitions. Single source of truth for target state moves."""
from __future__ import annotations

import sqlite3

VALID_TRANSITIONS: set[tuple[str, str]] = {
    ("pending", "processed"),
    ("pending", "dead"),                  # processing failed
    ("processed", "queued"),
    ("queued", "publishing"),
    ("publishing", "published"),
    ("publishing", "failed_retryable"),
    ("publishing", "dead"),
    ("failed_retryable", "publishing"),   # retry attempt
    ("failed_retryable", "dead"),         # max attempts
}


class IllegalTransition(RuntimeError):
    pass


def transition(
    conn: sqlite3.Connection,
    target_id: int,
    to_status: str,
    *,
    platform_post_id: str | None = None,
    processed_path: str | None = None,
    error: str | None = None,
) -> None:
    row = conn.execute(
        "SELECT status FROM targets WHERE id = ?", (target_id,)
    ).fetchone()
    if row is None:
        raise IllegalTransition(f"target {target_id} not found")

    cur = row["status"]
    if (cur, to_status) not in VALID_TRANSITIONS:
        raise IllegalTransition(f"target {target_id}: {cur} -> {to_status} not allowed")

    fields = ["status = ?", "updated_at = CURRENT_TIMESTAMP"]
    values: list = [to_status]
    if platform_post_id is not None:
        fields.append("platform_post_id = ?")
        values.append(platform_post_id)
    if processed_path is not None:
        fields.append("processed_path = ?")
        values.append(processed_path)
    values.append(target_id)

    with conn:
        conn.execute(
            f"UPDATE targets SET {', '.join(fields)} WHERE id = ?",
            values,
        )
