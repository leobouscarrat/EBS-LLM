"""Tests for DB schema and queue."""

from datetime import datetime

from ebs_llm.db import get_connection
from ebs_llm.queue import dequeue, enqueue, mark_done, pending_count


def test_tables_created(tmp_db):
    conn = get_connection(tmp_db)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"articles", "events", "kb_edges", "queue"} <= tables


def test_enqueue_dequeue(tmp_db):
    enqueue("relevance", {"url": "https://example.com", "title": "Test"}, db_path=tmp_db)
    assert pending_count("relevance", db_path=tmp_db) == 1

    result = dequeue("relevance", db_path=tmp_db)
    assert result is not None
    qid, payload = result
    assert payload["url"] == "https://example.com"
    assert pending_count("relevance", db_path=tmp_db) == 0


def test_mark_done(tmp_db):
    enqueue("extractor", {"article_id": 1}, db_path=tmp_db)
    qid, _ = dequeue("extractor", db_path=tmp_db)
    mark_done(qid, db_path=tmp_db)

    conn = get_connection(tmp_db)
    row = conn.execute("SELECT status FROM queue WHERE id=?", (qid,)).fetchone()
    assert row["status"] == "done"


def test_dequeue_empty_returns_none(tmp_db):
    assert dequeue("novelty", db_path=tmp_db) is None
