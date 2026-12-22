"""Tests for the multi-source scraper registry and pipeline source selection.

Covers issue #16: ``ebs-run --source who_don|padiweb|all``, cross-source URL
deduplication before enqueue, and the rule that one failing source never takes
down the run.
"""

import pytest

from ebs_llm import pipeline
from ebs_llm.db import get_connection
from ebs_llm.schemas import Article
from ebs_llm.scraper import SOURCES, fetch


def _article(url: str, source: str = "who_don", title: str = "Cholera - Haiti") -> Article:
    return Article(
        url=url,
        source=source,
        title=title,
        content="An outbreak was reported.",
        lang="en",
        scraped_at="2026-03-04T00:00:00",
    )


def _queued_urls(db_path: str) -> list[str]:
    """Return every url currently sitting on the 'scraped' stage."""
    import json

    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT payload FROM queue WHERE stage = 'scraped' ORDER BY id"
        ).fetchall()
    return [json.loads(r["payload"])["url"] for r in rows]


# ── registry ──────────────────────────────────────────────────────────────────


def test_registry_exposes_both_sources():
    """SOURCES maps the CLI names to their fetch callables."""
    assert set(SOURCES) == {"who_don", "padiweb"}
    assert all(callable(fn) for fn in SOURCES.values())


def test_fetch_dispatches_to_the_named_source(monkeypatch):
    """fetch(name, ...) calls exactly the selected source's callable."""
    calls = {}

    def fake_padiweb(n: int = 20, **kw) -> list[Article]:
        calls["padiweb"] = n
        return [_article("https://padi", source="padiweb")]

    monkeypatch.setitem(SOURCES, "padiweb", fake_padiweb)

    articles = fetch("padiweb", n=7)

    assert calls == {"padiweb": 7}
    assert articles[0].source == "padiweb"


def test_fetch_rejects_an_unknown_source_name():
    """A typo'd source is a hard error, not a silent empty run."""
    with pytest.raises(KeyError):
        fetch("medisys", n=1)


# ── pipeline source selection ─────────────────────────────────────────────────


def test_run_defaults_to_all_sources(tmp_db, monkeypatch):
    """run() with no source fetches both who_don and padiweb."""
    seen = []
    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: seen.append("who_don") or [])
    monkeypatch.setitem(SOURCES, "padiweb", lambda n=20, **kw: seen.append("padiweb") or [])
    _patch_all_workers(monkeypatch)

    pipeline.run(n=1, db_path=tmp_db)

    assert sorted(seen) == ["padiweb", "who_don"]


def test_run_with_explicit_source_fetches_only_that_source(tmp_db, monkeypatch):
    """--source padiweb must not hit WHO DON."""
    seen = []
    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: seen.append("who_don") or [])
    monkeypatch.setitem(SOURCES, "padiweb", lambda n=20, **kw: seen.append("padiweb") or [])
    _patch_all_workers(monkeypatch)

    pipeline.run(n=1, source="padiweb", db_path=tmp_db)

    assert seen == ["padiweb"]


def test_failing_source_is_logged_and_skipped(tmp_db, monkeypatch):
    """One source raising must not stop the other from enqueuing (--source all)."""

    def boom(n: int = 20, **kw):
        raise RuntimeError("padiweb is down")

    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: [_article("https://who")])
    monkeypatch.setitem(SOURCES, "padiweb", boom)
    _patch_all_workers(monkeypatch)

    pipeline.run(n=1, source="all", db_path=tmp_db)

    assert _queued_urls(tmp_db) == ["https://who"]


def test_explicit_single_source_failure_propagates(tmp_db, monkeypatch):
    """Asking for one source that fails should surface the error, not hide it."""

    def boom(n: int = 20, **kw):
        raise RuntimeError("padiweb is down")

    monkeypatch.setitem(SOURCES, "padiweb", boom)
    _patch_all_workers(monkeypatch)

    with pytest.raises(RuntimeError):
        pipeline.run(n=1, source="padiweb", db_path=tmp_db)


# ── cross-source deduplication ────────────────────────────────────────────────


def test_duplicate_url_within_one_run_is_enqueued_once(tmp_db, monkeypatch):
    """Two sources returning the same URL must yield a single queued article."""
    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: [_article("https://same")])
    monkeypatch.setitem(
        SOURCES, "padiweb", lambda n=20, **kw: [_article("https://same", source="padiweb")]
    )
    _patch_all_workers(monkeypatch)

    pipeline.run(n=1, source="all", db_path=tmp_db)

    assert _queued_urls(tmp_db) == ["https://same"]


def test_url_already_in_articles_table_is_not_enqueued(tmp_db, monkeypatch):
    """A URL we have processed before is skipped before it reaches the queue."""
    with get_connection(tmp_db) as conn:
        conn.execute(
            """INSERT INTO articles (url, source, title, content, lang, scraped_at)
               VALUES ('https://seen', 'who_don', 'old', 'old', 'en', '2026-01-01')"""
        )
    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: [_article("https://seen")])
    monkeypatch.setitem(SOURCES, "padiweb", lambda n=20, **kw: [])
    _patch_all_workers(monkeypatch)

    pipeline.run(n=1, source="all", db_path=tmp_db)

    assert _queued_urls(tmp_db) == []


def test_distinct_urls_from_both_sources_are_all_enqueued(tmp_db, monkeypatch):
    """Normal case: each source's distinct articles all reach the queue."""
    monkeypatch.setitem(SOURCES, "who_don", lambda n=20, **kw: [_article("https://who")])
    monkeypatch.setitem(
        SOURCES, "padiweb", lambda n=20, **kw: [_article("https://padi", source="padiweb")]
    )
    _patch_all_workers(monkeypatch)

    pipeline.run(n=1, source="all", db_path=tmp_db)

    assert sorted(_queued_urls(tmp_db)) == ["https://padi", "https://who"]


# ── CLI parsing ───────────────────────────────────────────────────────────────


def test_main_parses_source_flag(tmp_db, monkeypatch):
    """main() reads --source and forwards it, defaulting to 'all'."""
    captured = {}

    def fake_run(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(pipeline, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["ebs-run", "--source", "padiweb", "5"])

    pipeline.main(db_path=tmp_db)

    assert captured["source"] == "padiweb"
    assert captured["n"] == 5


def test_main_defaults_source_to_all(tmp_db, monkeypatch):
    """No --source means every registered source runs."""
    captured = {}
    monkeypatch.setattr(pipeline, "run", lambda **kw: captured.update(kw))
    monkeypatch.setattr("sys.argv", ["ebs-run"])

    pipeline.main(db_path=tmp_db)

    assert captured["source"] == "all"


def _patch_all_workers(monkeypatch) -> None:
    """Replace the four stage workers with no-op mocks for orchestration tests."""
    for name in ("RelevanceWorker", "ExtractorWorker", "NormalizerWorker", "ScorerWorker"):
        monkeypatch.setattr(
            pipeline, name, lambda **kw: type("W", (), {"run_all": lambda self: 0})()
        )
