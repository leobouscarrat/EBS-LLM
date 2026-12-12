"""SQLite-backed queue between pipeline stages (ADR-002).

Each stage inserts items; the worker for that stage dequeues with an atomic
``UPDATE … RETURNING`` lock, processes the payload, and enqueues the result
onto the next stage. Stuck items (crashed mid-processing) are rescued by
``rescue_stale()`` once their lock window expires.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Any

from .config import config
from .db import get_connection

logger = logging.getLogger(__name__)

# The queue is a transient work list, not a record of truth (articles/events are),
# so init_queue() resets it on every run. This also avoids ALTER TABLE
# compatibility problems with DBs created by earlier schema versions.
_QUEUE_SCHEMA = """
DROP TABLE IF EXISTS queue;
CREATE TABLE queue (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    stage         TEXT    NOT NULL,   -- target stage: 'scraped'|'filtered'|'extracted'|'scored'
    payload       TEXT    NOT NULL,   -- JSON blob
    inserted_at   TEXT    NOT NULL,
    picked_at     TEXT,
    done_at       TEXT,
    status        TEXT    NOT NULL DEFAULT 'pending',  -- pending | processing | done | error
    locked_until  TEXT,               -- ISO 8601; NULL = not locked
    error_message TEXT                -- populated on status='error'
);
CREATE INDEX idx_queue_stage_status ON queue(stage, status);
"""


def _now() -> datetime:
    """Return the current UTC time as a naive datetime (matches stored timestamps)."""
    return datetime.utcnow()


def init_queue(db_path: str | None = None) -> None:
    """Create (or reset) the queue table and its index.

    The queue is dropped and recreated on every call — see the spec amendment
    on issue #12. Articles, events and the KB in the ``articles``/``events``/
    ``kb_edges`` tables are untouched.

    Args:
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.executescript(_QUEUE_SCHEMA)


def enqueue(stage: str, payload: dict[str, Any], db_path: str | None = None) -> int:
    """Push a JSON payload onto the queue for a given stage. Returns the row id."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO queue (stage, payload, inserted_at) VALUES (?, ?, ?)",
            (stage, json.dumps(payload), _now().isoformat()),
        )
        return cur.lastrowid


def dequeue(
    stage: str, lock_window_minutes: int | None = None, db_path: str | None = None
) -> tuple[int, dict] | None:
    """Atomically pick the oldest available item for a stage and lock it.

    A single ``UPDATE … RETURNING`` statement claims the row, so two concurrent
    workers can never pick the same item. The row is marked ``processing`` and
    locked until ``now + lock_window``.

    Args:
        stage: Stage name (``"scraped"``, ``"filtered"``, ``"extracted"``, ``"scored"``).
        lock_window_minutes: Minutes the item stays locked. Defaults to
            ``config.queue_lock_window_minutes``.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        A ``(queue_id, payload)`` tuple, or ``None`` if nothing is available.
    """
    window = (
        config.queue_lock_window_minutes if lock_window_minutes is None else lock_window_minutes
    )
    now = _now()
    locked_until = (now + timedelta(minutes=window)).isoformat()
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            UPDATE queue
            SET status = 'processing',
                locked_until = ?,
                picked_at = ?
            WHERE id = (
                SELECT id FROM queue
                WHERE stage = ? AND status = 'pending'
                  AND (locked_until IS NULL OR locked_until < ?)
                ORDER BY id LIMIT 1
            )
            RETURNING id, payload
            """,
            (locked_until, now.isoformat(), stage, now.isoformat()),
        ).fetchone()
        if row is None:
            return None
        return row["id"], json.loads(row["payload"])


def rescue_stale(stage: str, timeout_minutes: int | None = None, db_path: str | None = None) -> int:
    """Return stuck ``processing`` items to ``pending``.

    Args:
        stage: Stage whose stuck items should be rescued.
        timeout_minutes: How long a lock may be held before it is considered
            dead. Defaults to ``config.queue_lock_window_minutes``.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        Number of rows rescued.
    """
    window = config.queue_lock_window_minutes if timeout_minutes is None else timeout_minutes
    cutoff = (_now() - timedelta(minutes=window)).isoformat()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE queue SET status = 'pending', locked_until = NULL
            WHERE stage = ? AND status = 'processing' AND locked_until < ?
            """,
            (stage, cutoff),
        )
        rescued = cur.rowcount
    if rescued:
        logger.info("Rescued %d stale item(s) on stage '%s'.", rescued, stage)
    return rescued


def mark_done(queue_id: int, db_path: str | None = None) -> None:
    """Mark a queue item as successfully processed.

    Args:
        queue_id: Primary key of the queue row to update.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE queue SET status='done', done_at=?, locked_until=NULL WHERE id=?",
            (_now().isoformat(), queue_id),
        )


def mark_error(queue_id: int, message: str | None = None, db_path: str | None = None) -> None:
    """Mark a queue item as failed and store the error message.

    Args:
        queue_id: Primary key of the queue row to update.
        message: Exception message (``str(exc)``) to persist in ``error_message``.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.execute(
            """UPDATE queue SET status='error', done_at=?, locked_until=NULL, error_message=?
               WHERE id=?""",
            (_now().isoformat(), message, queue_id),
        )


def pending_count(stage: str, db_path: str | None = None) -> int:
    """Return the number of pending items for a given pipeline stage.

    Args:
        stage: Stage name (``"scraped"``, ``"filtered"``, ``"extracted"``, ``"scored"``).
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        Count of queue rows with status ``"pending"`` for that stage.
    """
    with get_connection(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM queue WHERE stage=? AND status='pending'", (stage,)
        ).fetchone()[0]
