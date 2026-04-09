"""Simple SQLite-backed queue between pipeline blocks.

Each stage inserts items; the next stage polls and processes them.
Uses atomic UPDATE...RETURNING for safe dequeue (SQLite >= 3.35).
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from .db import get_connection

_QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS queue (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    stage         TEXT    NOT NULL,
    payload       TEXT    NOT NULL,
    inserted_at   TEXT    NOT NULL,
    picked_at     TEXT,
    done_at       TEXT,
    locked_until  TEXT,
    error_message TEXT,
    status        TEXT    NOT NULL DEFAULT 'pending'
);
CREATE INDEX IF NOT EXISTS idx_queue_stage_status ON queue(stage, status);
"""


def init_queue(db_path: str | None = None) -> None:
    """Drop and recreate the queue table.

    Existing queue content is intentionally discarded on each pipeline run.

    Args:
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.execute("DROP TABLE IF EXISTS queue")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS queue (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                stage         TEXT    NOT NULL,
                payload       TEXT    NOT NULL,
                inserted_at   TEXT    NOT NULL,
                picked_at     TEXT,
                done_at       TEXT,
                locked_until  TEXT,
                error_message TEXT,
                status        TEXT    NOT NULL DEFAULT 'pending'
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_queue_stage_status ON queue(stage, status)")


def enqueue(stage: str, payload: dict[str, Any], db_path: str | None = None) -> int:
    """Push a JSON payload onto the queue for a given stage. Returns the row id."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO queue (stage, payload, inserted_at) VALUES (?, ?, ?)",
            (stage, json.dumps(payload), datetime.now(UTC).isoformat()),
        )
        return cur.lastrowid


def dequeue(
    stage: str, db_path: str | None = None, lock_minutes: int = 10
) -> tuple[int, dict] | None:
    """Atomically pick the oldest pending item for a stage using UPDATE...RETURNING.

    Sets ``locked_until`` to now + ``lock_minutes`` to prevent other workers from
    picking the same item. Items whose ``locked_until`` has expired are eligible
    for re-pickup.

    Args:
        stage: Stage name (e.g. ``"scraped"``, ``"filtered"``).
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
        lock_minutes: Duration in minutes to lock the item.

    Returns:
        A ``(queue_id, payload)`` tuple, or ``None`` if the queue is empty.
    """
    now = datetime.now(UTC)
    locked_until = (now + timedelta(minutes=lock_minutes)).isoformat()
    now_iso = now.isoformat()

    with get_connection(db_path) as conn:
        row = conn.execute(
            """UPDATE queue
               SET status = 'processing',
                   locked_until = ?,
                   picked_at = ?
               WHERE id = (
                   SELECT id FROM queue
                   WHERE stage = ? AND status = 'pending'
                     AND (locked_until IS NULL OR locked_until < ?)
                   ORDER BY id LIMIT 1
               )
               RETURNING id, payload""",
            (locked_until, now_iso, stage, now_iso),
        ).fetchone()
        if row is None:
            return None
        return row["id"], json.loads(row["payload"])


def mark_done(queue_id: int, db_path: str | None = None) -> None:
    """Mark a queue item as successfully processed.

    Args:
        queue_id: Primary key of the queue row to update.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE queue SET status='done', done_at=? WHERE id=?",
            (datetime.now(UTC).isoformat(), queue_id),
        )


def mark_error(queue_id: int, message: str = "", db_path: str | None = None) -> None:
    """Mark a queue item as failed and store the error message.

    Args:
        queue_id: Primary key of the queue row to update.
        message: Error message to store (e.g. exception string).
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE queue SET status='error', done_at=?, error_message=? WHERE id=?",
            (datetime.now(UTC).isoformat(), message, queue_id),
        )


def rescue_stale(stage: str, timeout_minutes: int, db_path: str | None = None) -> int:
    """Reset stale processing items back to pending.

    Items that have been in ``'processing'`` status with ``locked_until`` in the
    past are considered stuck and are reset to ``'pending'``.

    Args:
        stage: Stage name to scan for stale items.
        timeout_minutes: Items locked for longer than this are rescued.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        Number of items rescued.
    """
    cutoff = (datetime.now(UTC) - timedelta(minutes=timeout_minutes)).isoformat()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """UPDATE queue
               SET status = 'pending', locked_until = NULL
               WHERE stage = ? AND status = 'processing'
                 AND locked_until IS NOT NULL AND locked_until < ?""",
            (stage, cutoff),
        )
        return cur.rowcount


def pending_count(stage: str, db_path: str | None = None) -> int:
    """Return the number of pending items for a given pipeline stage.

    Args:
        stage: Stage name (e.g. ``"scraped"``, ``"filtered"``).
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        Count of queue rows with status ``"pending"`` for that stage.
    """
    with get_connection(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM queue WHERE stage=? AND status='pending'", (stage,)
        ).fetchone()[0]
