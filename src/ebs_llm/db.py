"""SQLite database setup and helpers.

Tables: articles, events, kb_edges (see SPEC §5.4).
"""

import logging
import sqlite3
from pathlib import Path

from .config import config

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    url         TEXT    UNIQUE NOT NULL,
    source      TEXT    NOT NULL,
    title       TEXT    NOT NULL,
    content     TEXT    NOT NULL,
    lang        TEXT    NOT NULL DEFAULT 'en',
    scraped_at  TEXT    NOT NULL,
    score_interest  REAL,
    score_novelty   REAL,
    score_final     REAL,
    processed_at    TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id      INTEGER NOT NULL REFERENCES articles(id),
    disease         TEXT    NOT NULL,
    disease_id      TEXT,
    location        TEXT    NOT NULL,
    country_code    TEXT,
    date_start      TEXT    NOT NULL,
    population      TEXT    NOT NULL DEFAULT 'human',
    epi_status      TEXT    NOT NULL DEFAULT 'unknown',
    extracted_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_edges (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    disease         TEXT    NOT NULL,
    location        TEXT    NOT NULL,
    population      TEXT    NOT NULL DEFAULT 'human',
    epi_status      TEXT    NOT NULL,
    first_seen      TEXT    NOT NULL,
    last_seen       TEXT    NOT NULL,
    article_count   INTEGER NOT NULL DEFAULT 1,
    UNIQUE(disease, location, population)
);

CREATE INDEX IF NOT EXISTS idx_kb_disease_location ON kb_edges(disease, location);
CREATE INDEX IF NOT EXISTS idx_articles_score ON articles(score_final DESC);
"""


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Return a SQLite connection with row factory and WAL mode.

    Creates the parent directory for the database file if it does not exist.

    Args:
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        An open ``sqlite3.Connection`` with ``row_factory`` set to
        ``sqlite3.Row`` and WAL journal mode enabled.
    """
    path = Path(db_path or config.db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _migrate(conn) -> None:
    """Add columns introduced in later schema versions (idempotent).

    SQLite does not support ``ALTER TABLE ADD COLUMN IF NOT EXISTS``,
    so each migration is wrapped in a try/except that silently ignores
    the "duplicate column name" error on already-migrated databases.
    """
    migrations = [
        "ALTER TABLE events ADD COLUMN disease_id TEXT",
        "ALTER TABLE events ADD COLUMN country_code TEXT",
    ]
    for sql in migrations:
        try:
            conn.execute(sql)
            logger.info("Migration applied: %s", sql)
        except Exception:
            pass  # column already exists


def init_db(db_path: str | None = None) -> None:
    """Create database tables and indexes if they do not already exist.

    Args:
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    with get_connection(db_path) as conn:
        conn.executescript(_SCHEMA)
        _migrate(conn)
