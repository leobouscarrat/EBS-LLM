"""Tests for Pydantic models."""

from ebs_llm.schemas import Article, EpiEvent, RelevanceResult


def test_article_defaults():
    a = Article(url="https://who.int/test", source="who_don", title="Test", content="content")
    assert a.lang == "en"
    assert a.scraped_at is not None


def test_epi_event():
    e = EpiEvent(disease="dengue", location="Brazil", date_start="2024-03-01")
    assert e.population == "human"
    assert e.epi_status == "unknown"


def test_relevance_result_clamps():
    r = RelevanceResult(score=0.85, relevant=True, justification="Dengue outbreak")
    assert 0.0 <= r.score <= 1.0
