"""Tests for pipeline orchestration over the multi-stage queue (ADR-002)."""

import json
from unittest.mock import patch

import pytest

from ebs_llm import pipeline
from ebs_llm.db import get_connection
from ebs_llm.queue import enqueue, init_queue
from ebs_llm.schemas import Article
from ebs_llm.scraper import SOURCES

_ARTICLE = Article(
    url="https://www.who.int/emergencies/disease-outbreak-news/item/2026-DON001",
    source="who_don",
    title="Cholera – Haiti",
    content="An outbreak of cholera was reported in Haiti on 3 March 2026.",
    lang="en",
    scraped_at="2026-03-04T00:00:00",
)

_INSERT_ARTICLE = """
INSERT INTO articles
   (url, source, title, content, lang, scraped_at,
    score_interest, score_novelty, score_final, processed_at)
VALUES (?, 'who_don', 'title', 'content', 'en', '2026-03-04', 0.5, 0.5, ?, 'x')
"""


def _start_workers() -> list:
    """Patch every worker class in the pipeline and return the mocks in stage order."""
    return [
        patcher.start()
        for patcher in (
            patch("ebs_llm.pipeline.RelevanceWorker"),
            patch("ebs_llm.pipeline.ExtractorWorker"),
            patch("ebs_llm.pipeline.NormalizerWorker"),
            patch("ebs_llm.pipeline.ScorerWorker"),
        )
    ]


def _stop_workers() -> None:
    """Stop the patches started by :func:`_start_workers`."""
    patch.stopall()


@pytest.fixture(autouse=True)
def _single_stubbed_source(monkeypatch):
    """Pin the run to one stubbed source so orchestration tests stay source-agnostic.

    ``run()`` defaults to ``source="all"``; without this every test would also
    hit the real PADI-web scraper. Yields the stub so tests can re-point it.
    """
    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: [_ARTICLE])
    monkeypatch.setitem(SOURCES, "padiweb", lambda n=20, **kw: [])


def test_run_runs_each_worker_in_pipeline_order(tmp_db, monkeypatch):
    """run() calls the four workers' run_all() in pipeline order."""
    order: list[str] = []
    mocks = _start_workers()
    try:
        for name, mock_cls in zip(
            ["relevance", "extractor", "normalizer", "scorer"], mocks, strict=True
        ):
            mock_cls.return_value.run_all.side_effect = lambda n=name: order.append(n)
        pipeline.run(n=1, db_path=tmp_db)
    finally:
        _stop_workers()

    assert order == ["relevance", "extractor", "normalizer", "scorer"]


def test_run_enqueues_scraped_items(tmp_db):
    """run() enqueues every scraped article onto the 'scraped' stage."""
    _start_workers()
    try:
        pipeline.run(n=1, db_path=tmp_db)
    finally:
        _stop_workers()

    with get_connection(tmp_db) as conn:
        row = conn.execute("SELECT stage, payload FROM queue").fetchone()
    assert row["stage"] == "scraped"
    assert _ARTICLE.url in row["payload"]


def test_run_writes_no_results_json_by_default(tmp_db, tmp_path, monkeypatch):
    """run() writes no results.json unless export is requested."""
    monkeypatch.chdir(tmp_path)
    _start_workers()
    try:
        pipeline.run(n=1, db_path=tmp_db)
    finally:
        _stop_workers()

    assert not (tmp_path / "data" / "results.json").exists()


def test_process_article_is_gone(tmp_db):
    """The V1 god function _process_article() no longer exists."""
    assert not hasattr(pipeline, "_process_article")


def test_export_writes_empty_list_when_no_articles(tmp_db, tmp_path):
    """Export with no stored articles writes [] instead of raising."""
    target = tmp_path / "results.json"
    pipeline._write_results_json(str(target), db_path=tmp_db)

    assert json.loads(target.read_text()) == []


def test_export_sorts_articles_by_final_score(tmp_db, tmp_path):
    """Export reads the articles table and ranks by final score, descending."""
    with get_connection(tmp_db) as conn:
        for url, final in (("https://a", 0.2), ("https://b", 0.9)):
            conn.execute(_INSERT_ARTICLE, (url, final))

    target = tmp_path / "results.json"
    pipeline._write_results_json(str(target), db_path=tmp_db)

    rows = json.loads(target.read_text())
    assert [r["url"] for r in rows] == ["https://b", "https://a"]
    assert rows[0]["score_final"] == 0.9


def test_export_includes_article_events(tmp_db, tmp_path):
    """Export nests each article's stored events under its own row."""
    with get_connection(tmp_db) as conn:
        conn.execute(_INSERT_ARTICLE, ("https://a", 0.5))
        article_id = conn.execute("SELECT id FROM articles").fetchone()[0]
        conn.execute(
            """INSERT INTO events (article_id, disease, location, date_start, extracted_at)
               VALUES (?, 'cholera', 'Haiti', '2026-03-03', 'x')""",
            (article_id,),
        )

    target = tmp_path / "results.json"
    pipeline._write_results_json(str(target), db_path=tmp_db)

    rows = json.loads(target.read_text())
    assert len(rows[0]["events"]) == 1
    assert rows[0]["events"][0]["disease"] == "cholera"


def test_run_with_export_writes_file(tmp_db, tmp_path, monkeypatch):
    """run(export=True) writes the results file, even with no stored articles."""
    target = tmp_path / "out" / "results.json"
    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: [])
    _start_workers()
    try:
        pipeline.run(n=1, export=True, output=str(target), db_path=tmp_db)
    finally:
        _stop_workers()

    assert json.loads(target.read_text()) == []


def test_main_parses_export_flag_and_count(tmp_db):
    """main() accepts --export and a positional article count, in either order."""
    with patch.object(pipeline, "run") as mock_run, patch("sys.argv", ["ebs-run", "--export", "5"]):
        pipeline.main(db_path=tmp_db)

    mock_run.assert_called_once()
    kwargs = mock_run.call_args.kwargs
    assert kwargs["export"] is True
    assert kwargs["n"] == 5


def test_main_defaults_to_no_export_and_twenty_articles(tmp_db):
    """main() defaults to export off and 20 articles."""
    with patch.object(pipeline, "run") as mock_run, patch("sys.argv", ["ebs-run"]):
        pipeline.main(db_path=tmp_db)

    kwargs = mock_run.call_args.kwargs
    assert kwargs["export"] is False
    assert kwargs["n"] == 20


def test_init_queue_is_rerunnable(tmp_db):
    """init_queue() can run again between pipeline runs without error."""
    init_queue(tmp_db)
    init_queue(tmp_db)
    enqueue("scraped", {"url": "https://x"}, db_path=tmp_db)
