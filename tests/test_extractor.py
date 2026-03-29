"""Tests for the event extractor (mocked LLM)."""

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from ebs_llm.extractor.event import ExtractionResult, extract_events
from ebs_llm.schemas import Article, EpiEvent


def make_article(**kwargs) -> Article:
    defaults = dict(
        url="https://who.int/test",
        source="who_don",
        title="Nipah virus infection - Bangladesh",
        content=(
            "On 1 February 2026, WHO was notified of a confirmed Nipah virus case "
            "in a 30-year-old male from Faridpur district, Bangladesh. "
            "The patient developed fever and encephalitis and died on 5 February."
        ),
        scraped_at=datetime(2026, 2, 6),
    )
    return Article(**(defaults | kwargs))


def make_mock_client(events: list[EpiEvent]) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.return_value = ExtractionResult(events=events)
    return client


# ── tests ─────────────────────────────────────────────────────────────────────


def test_extract_single_event():
    expected = EpiEvent(
        disease="Nipah virus",
        location="Bangladesh",
        date_start="2026-02-01",
        population="human",
        epi_status="sporadic",
    )
    client = make_mock_client([expected])
    events = extract_events(make_article(), client=client)

    assert len(events) == 1
    assert events[0].disease == "Nipah virus"
    assert events[0].location == "Bangladesh"
    assert events[0].epi_status == "sporadic"


def test_extract_multiple_countries():
    """One disease, two affected countries → two events."""
    events_expected = [
        EpiEvent(disease="mpox", location="United Kingdom", date_start="2026-01-10", epi_status="sporadic"),
        EpiEvent(disease="mpox", location="India", date_start="2026-01-15", epi_status="sporadic"),
    ]
    client = make_mock_client(events_expected)
    events = extract_events(make_article(title="Mpox detected in UK and India"), client=client)

    assert len(events) == 2
    locations = {e.location for e in events}
    assert "United Kingdom" in locations
    assert "India" in locations


def test_extract_returns_empty_for_non_epi_article():
    client = make_mock_client([])
    events = extract_events(
        make_article(title="WHO releases 2026 budget", content="Budget policy text."),
        client=client,
    )
    assert events == []


def test_extract_returns_empty_on_llm_error():
    client = MagicMock()
    client.chat.completions.create.side_effect = Exception("timeout")
    events = extract_events(make_article(), client=client)
    assert events == []


def test_epi_status_values():
    for status in ["sporadic", "epidemic_rising", "epidemic_falling", "endemic", "unknown"]:
        e = EpiEvent(disease="dengue", location="Brazil", date_start="2026-01-01", epi_status=status)
        assert e.epi_status == status
