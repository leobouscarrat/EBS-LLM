"""Tests for the LLM relevance filter (mocked — no real Ollama calls)."""

from unittest.mock import MagicMock, patch

import pytest

from ebs_llm.schemas import Article, RelevanceResult
from ebs_llm.relevance.filter import filter_articles, score_article


def make_article(**kwargs) -> Article:
    defaults = dict(
        url="https://who.int/test",
        source="who_don",
        title="Nipah virus infection - Bangladesh",
        content="A confirmed case of Nipah virus was detected in Faridpur, Bangladesh.",
    )
    return Article(**(defaults | kwargs))


def make_mock_client(score: float, relevant: bool, justification: str = "test") -> MagicMock:
    result = RelevanceResult(score=score, relevant=relevant, justification=justification)
    client = MagicMock()
    client.chat.completions.create.return_value = result
    return client


# ── score_article ─────────────────────────────────────────────────────────────


def test_score_relevant_article():
    client = make_mock_client(score=0.92, relevant=True, justification="Nipah outbreak detected")
    result = score_article(make_article(), client=client)
    assert result.score == pytest.approx(0.92)
    assert result.relevant is True


def test_score_irrelevant_article():
    client = make_mock_client(score=0.1, relevant=False, justification="Policy article")
    result = score_article(
        make_article(title="WHO releases new funding guidelines", content="Funding policy text."),
        client=client,
    )
    assert result.relevant is False
    assert result.score < 0.5


def test_score_fallback_on_llm_error():
    """When LLM fails, returns a conservative score of 0.5 (keep article)."""
    client = MagicMock()
    client.chat.completions.create.side_effect = Exception("Connection refused")
    result = score_article(make_article(), client=client)
    assert result.score == pytest.approx(0.5)
    assert result.relevant is True
    assert "Scoring failed" in result.justification


# ── filter_articles ───────────────────────────────────────────────────────────


def test_filter_articles_returns_all():
    """filter_articles returns all articles (caller applies threshold)."""
    articles = [
        make_article(title="Dengue outbreak Brazil", url="https://who.int/1"),
        make_article(title="WHO budget 2026", url="https://who.int/2"),
    ]
    scores = [
        RelevanceResult(score=0.9, relevant=True, justification="Outbreak"),
        RelevanceResult(score=0.1, relevant=False, justification="Budget"),
    ]

    client = MagicMock()
    client.chat.completions.create.side_effect = scores

    results = filter_articles(articles, client=client)
    assert len(results) == 2
    assert results[0][1].relevant is True
    assert results[1][1].relevant is False


def test_filter_preserves_order():
    articles = [make_article(url=f"https://who.int/{i}") for i in range(3)]
    client = MagicMock()
    client.chat.completions.create.side_effect = [
        RelevanceResult(score=float(i) / 10, relevant=i > 5, justification="x")
        for i in range(3)
    ]
    results = filter_articles(articles, client=client)
    urls = [a.url for a, _ in results]
    assert urls == [f"https://who.int/{i}" for i in range(3)]
