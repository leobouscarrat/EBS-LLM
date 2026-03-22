"""Simple SQLite-backed queue between pipeline blocks.

Each stage inserts items; the next stage polls and processes them.
"""

import json
from datetime import datetime
from typing import Any

from .db import get_connection

_QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS queue (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    stage       TEXT    NOT NULL,   -- target stage: 'relevance', 'extractor', 'novelty'
    payload     TEXT    NOT NULL,   -- JSON blob
    inserted_at TEXT    NOT NULL,
    picked_at   TEXT,
    done_at     TEXT,
    status      TEXT    NOT NULL DEFAULT 'pending'  -- pending | processing | done | error
);
CREATE INDEX IF NOT EXISTS idx_queue_stage_status ON queue(stage, status);
"""


def init_queue(db_path: str | None = None) -> None:
    """Create the queue table and its index if they do not already exist.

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
            (stage, json.dumps(payload), datetime.utcnow().isoformat()),
        )
        return cur.lastrowid


def dequeue(stage: str, db_path: str | None = None) -> tuple[int, dict] | None:
    """Atomically pick the oldest pending item for a stage.

    Args:
        stage: Stage name (e.g. ``"relevance"``, ``"extractor"``, ``"novelty"``).
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        A ``(queue_id, payload)`` tuple, or ``None`` if the queue is empty.
    """
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, payload FROM queue WHERE stage=? AND status='pending' ORDER BY id LIMIT 1",
            (stage,),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE queue SET status='processing', picked_at=? WHERE id=?",
            (datetime.utcnow().isoformat(), row["id"]),
        )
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
            (datetime.utcnow().isoformat(), queue_id),
        )


def mark_error(queue_id: int, db_path: str | None = None) -> None:
    """Mark a queue item as failed.

    Args:
        queue_id: Primary key of the queue row to update.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE queue SET status='error', done_at=? WHERE id=?",
            (datetime.utcnow().isoformat(), queue_id),
        )


def pending_count(stage: str, db_path: str | None = None) -> int:
    """Return the number of pending items for a given pipeline stage.

    Args:
        stage: Stage name (e.g. ``"relevance"``, ``"extractor"``, ``"novelty"``).
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        Count of queue rows with status ``"pending"`` for that stage.
    """
    with get_connection(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM queue WHERE stage=? AND status='pending'", (stage,)
        ).fetchone()[0]
