"""
Tests for the WHO DON scraper.
Uses httpx mock to avoid real network calls.
"""

import pytest
import httpx
from unittest.mock import patch, MagicMock

from ebs_llm.scraper.who_don import fetch_recent, _fetch_listing, _fetch_article

# ── fixtures ──────────────────────────────────────────────────────────────────

FAKE_LISTING = {
    "value": [
        {
            "Title": "Nipah virus infection - Bangladesh",
            "ItemDefaultUrl": "/2026-DON594",
            "PublicationDateAndTime": "2026-02-06T19:00:00Z",
        }
    ]
}

FAKE_ARTICLE_HTML = """
<html><body>
  <h1>Nipah virus infection - Bangladesh</h1>
  <span class="date">6 February 2026</span>
  <div class="don-content">
    On 1 February 2026, WHO was notified of a confirmed case of Nipah virus infection
    in a 30-year-old male from Faridpur district, Bangladesh. The patient developed
    fever and encephalitis and died on 5 February. Contact tracing is ongoing.
  </div>
</body></html>
"""


# ── unit tests ────────────────────────────────────────────────────────────────

def make_mock_client(listing_json, article_html):
    """Return a fake httpx.Client that returns preset responses."""
    client = MagicMock()

    listing_resp = MagicMock()
    listing_resp.raise_for_status = MagicMock()
    listing_resp.json.return_value = listing_json

    article_resp = MagicMock()
    article_resp.raise_for_status = MagicMock()
    article_resp.text = article_html

    def get(url, **kwargs):
        if "api/emergencies" in url:
            return listing_resp
        return article_resp

    client.get.side_effect = get
    return client


def test_fetch_article_parses_fields():
    client = make_mock_client(FAKE_LISTING, FAKE_ARTICLE_HTML)
    item = FAKE_LISTING["value"][0]
    article = _fetch_article(client, item)

    assert article is not None
    assert "Nipah" in article.title
    assert "Bangladesh" in article.title
    assert "encephalitis" in article.content
    assert article.source == "who_don"
    assert article.lang == "en"
    assert article.scraped_at.year == 2026


def test_fetch_article_missing_content_returns_none():
    html_no_content = "<html><body><h1>Title</h1></body></html>"
    client = make_mock_client(FAKE_LISTING, html_no_content)
    result = _fetch_article(client, FAKE_LISTING["value"][0])
    assert result is None


def test_fetch_listing_returns_items():
    client = make_mock_client(FAKE_LISTING, FAKE_ARTICLE_HTML)
    items = _fetch_listing(client, top=5, skip=0)
    assert len(items) == 1
    assert items[0]["Title"] == "Nipah virus infection - Bangladesh"
