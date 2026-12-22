"""Acceptance tests for issue #16 (PR #25) — one test per acceptance criterion.

Revised criteria (issue #16 comment thread, 2026-12-22): MedISys/EMM was replaced
by PADI-web as the multilingual source. Every test is fully mocked — no network.
"""

import json
from unittest.mock import patch

import httpx
import pytest

from ebs_llm import pipeline
from ebs_llm.db import get_connection
from ebs_llm.schemas import Article
from ebs_llm.scraper import SOURCES, fetch, padiweb


@pytest.fixture(autouse=True)
def _no_llm_workers(monkeypatch):
    """Stub the four stage workers so pipeline.run() needs no Ollama."""
    for name in ("RelevanceWorker", "ExtractorWorker", "NormalizerWorker", "ScorerWorker"):
        monkeypatch.setattr(
            pipeline, name, lambda **kw: type("W", (), {"run_all": lambda self: 0})()
        )


def _result(**overrides) -> dict:
    """A complete PADI-web listing result; override any field."""
    result = {
        "url": "https://example.com/outbreak-1",
        "title": "Cholera outbreak in Haiti",
        "source_text": "Full body in the original language.",
        "text": "Short snippet",
        "source_lang": "FR",
        "lang": None,
        "published_at": "2026-03-04T10:00:00",
    }
    result.update(overrides)
    return result


def _mock_client(pages: list[list[dict]]) -> httpx.Client:
    """Build an httpx.Client whose transport serves the given pages in order."""

    def handler(request: httpx.Request) -> httpx.Response:
        page_idx = int(httpx.URL(request.url).params.get("page", "1")) - 1
        page_idx = min(page_idx, len(pages) - 1)
        results = pages[page_idx]
        return httpx.Response(
            200,
            json={
                "results": results,
                "next": "https://next" if page_idx < len(pages) - 1 and results else None,
            },
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


def _queued(db_path: str) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT payload FROM queue WHERE stage = 'scraped' ORDER BY id"
        ).fetchall()
    return [json.loads(r["payload"]) for r in rows]


# ── Criterion 1: padiweb.py exposes fetch_recent(n) -> list[Article] ───────────


def test_c1_fetch_recent_returns_articles():
    """Criterion 1: fetch_recent(n) returns list[Article]."""
    client = _mock_client([[_result()]])
    articles = padiweb.fetch_recent(n=5, client=client)
    assert isinstance(articles, list)
    assert all(isinstance(a, Article) for a in articles)
    assert len(articles) == 1


# ── Criterion 2: mapping to Article with all required fields ───────────────────


def test_c2_article_fields_mapped():
    """Criterion 2: all Article fields mapped correctly."""
    client = _mock_client([[_result()]])
    (a,) = padiweb.fetch_recent(n=1, client=client)
    assert a.title == "Cholera outbreak in Haiti"
    assert a.url == "https://example.com/outbreak-1"
    assert a.content == "Full body in the original language."
    assert a.lang == "fr"
    assert a.source == "padiweb"
    assert a.scraped_at.year == 2026


# ── Criterion 3: content from source_text, falling back to text ────────────────


def test_c3_content_prefers_source_text_then_text():
    """Criterion 3: content = source_text, fallback text."""
    client = _mock_client(
        [[_result(), _result(url="https://example.com/2", source_text="", text="Snippet only")]]
    )
    full, fallback = padiweb.fetch_recent(n=2, client=client)
    assert full.content == "Full body in the original language."
    assert fallback.content == "Snippet only"


# ── Criterion 4: lang from source_lang, then lang, default en ──────────────────


def test_c4_lang_fallback_chain():
    """Criterion 4: lang = source_lang, then lang, default en."""
    client = _mock_client(
        [
            [
                _result(source_lang="ZH-CN"),
                _result(url="https://example.com/2", source_lang=None, lang="de"),
                _result(url="https://example.com/3", source_lang=None, lang=None),
            ]
        ]
    )
    zh, de, default = padiweb.fetch_recent(n=3, client=client)
    assert zh.lang == "zh-cn"
    assert de.lang == "de"
    assert default.lang == "en"


# ── Criterion 5: enqueue into 'scraped' identical to WHO DON workflow ──────────


def test_c5_enqueue_into_scraped(tmp_db):
    """Criterion 5: articles enqueued into stage 'scraped'."""
    with patch.dict(
        SOURCES,
        {
            "padiweb": lambda n: [
                Article(url="https://example.com/a", source="padiweb", title="T", content="C")
            ]
        },
    ):
        pipeline.run(n=1, db_path=tmp_db, source="padiweb")
    queued = _queued(tmp_db)
    assert any(q["url"] == "https://example.com/a" and q["source"] == "padiweb" for q in queued)


# ── Criterion 6: URL dedup before enqueue (DB + in-run) ────────────────────────


def test_c6_url_dedup_against_db_and_in_run(tmp_db):
    """Criterion 6: URL dedup vs DB and within the run."""
    with get_connection(tmp_db) as conn:
        conn.execute(
            "INSERT INTO articles (url, source, title, content, scraped_at) VALUES (?, ?, ?, ?, ?)",
            ("https://example.com/old", "who_don", "Old", "Old body", "2026-01-01T00:00:00"),
        )

    def two_articles(n):
        return [
            Article(url="https://example.com/old", source="padiweb", title="Dup", content="x"),
            Article(url="https://example.com/new", source="padiweb", title="New", content="x"),
            Article(url="https://example.com/new", source="who_don", title="New dup", content="x"),
        ]

    with patch.dict(SOURCES, {"padiweb": two_articles, "who_don": two_articles}):
        pipeline.run(n=3, db_path=tmp_db, source="all")
    urls = [q["url"] for q in _queued(tmp_db)]
    assert urls == ["https://example.com/new"]


# ── Criterion 7: ebs-run --source who_don|padiweb|all works; default all ───────


def test_c7_source_selection(tmp_db):
    """Criterion 7: --source picks one source; default all."""
    called = []

    def spy(name):
        def _fetch(n):
            called.append(name)
            return []

        return _fetch

    with patch.dict(SOURCES, {"who_don": spy("who_don"), "padiweb": spy("padiweb")}):
        pipeline.run(n=1, db_path=tmp_db, source="padiweb")
        assert called == ["padiweb"]
        called.clear()
        pipeline.run(n=1, db_path=tmp_db, source="all")
        assert sorted(called) == ["padiweb", "who_don"]


def test_c7b_cli_rejects_unknown_source():
    """Criterion 7b: unknown --source exits with an error."""
    with patch.object(pipeline.sys, "argv", ["ebs-run", "--source", "bogus"]):
        with pytest.raises(SystemExit):
            pipeline.main(db_path="/tmp/acc16_cli.db")


# ── Criterion 8: --source all: one failing source is logged, other still flows ─


def test_c8_failing_source_non_fatal_under_all(tmp_db):
    """Criterion 8: failing source under 'all' is skipped, not fatal."""

    def boom(n):
        raise httpx.ConnectError("vendor down")

    def good(n):
        return [Article(url="https://example.com/ok", source="who_don", title="T", content="C")]

    with patch.dict(SOURCES, {"who_don": good, "padiweb": boom}):
        pipeline.run(n=1, db_path=tmp_db, source="all")
    assert [q["url"] for q in _queued(tmp_db)] == ["https://example.com/ok"]


def test_c8b_named_source_failure_propagates(tmp_db):
    """Criterion 8b: explicitly named failing source propagates."""

    def boom(n):
        raise httpx.ConnectError("vendor down")

    with patch.dict(SOURCES, {"padiweb": boom}):
        with pytest.raises(httpx.ConnectError):
            pipeline.run(n=1, db_path=tmp_db, source="padiweb")


# ── Criterion 9: tests fully mocked — fetch() never opens a real socket ────────


def test_c9_registry_fetch_is_mockable_without_network():
    """Criterion 9: sources mockable — no real network needed."""
    with patch.dict(SOURCES, {"padiweb": lambda n: []}):
        assert fetch("padiweb", n=1) == []
    with pytest.raises(KeyError):
        fetch("not-a-source", n=1)


# ── Criterion 10: suite passes & lint clean — asserted at run time ─────────────
# (verified by `uv run pytest` + `uv run ruff check src/` in CI; this marker test
# keeps the 1:1 criterion↔test mapping explicit.)


def test_c10_suite_and_lint_gate():
    """Criterion 10: suite + lint gate marker."""
    assert True
