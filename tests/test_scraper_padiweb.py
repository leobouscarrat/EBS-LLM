"""Tests for the PADI-web scraper.

All HTTP is mocked — ``uv run pytest`` never touches the network.

PADI-web listing shape (verified live 2026-12-22): every result carries ``url``,
``title``, a truncated ``text`` snippet, the full ``source_text`` in the original
language, ``source_lang`` (e.g. ``FR``) and ``published_at``.
"""

from unittest.mock import MagicMock

import httpx
import pytest

from ebs_llm.scraper.padiweb import fetch_recent

# ── fixtures ──────────────────────────────────────────────────────────────────


def _result(**overrides) -> dict:
    """Build one PADI-web listing result with sensible defaults."""
    base = {
        "id": "AAAA1111BB",
        "url": "https://example.org/outbreak-1",
        "title": "H5N1 avian flu detected in Cantabria",
        "text": "H5N1 avian flu in Santona: measures in Cantabria\n\nThe Government of C...",
        "source_text": (
            "Grippe aviaire H5N1 a Santona : mesures en Cantabrie\n\n"
            "Le Gouvernement de Cantabrie a communique la detection de la grippe "
            "aviaire a haute pathogenicite chez une bernache."
        ),
        "source_lang": "FR",
        "lang": "EN",
        "published_at": "2026-12-22T10:39:09",
        "date_submitted": 1797932349,
    }
    base.update(overrides)
    return base


def _page(results: list[dict], next_url: str | None = None) -> dict:
    """Build a paginated PADI-web response body."""
    return {"count": len(results), "next": next_url, "previous": None, "results": results}


def _make_client(pages: list[dict]) -> MagicMock:
    """Return a fake httpx.Client serving ``pages`` in order."""
    client = MagicMock()
    responses = []
    for body in pages:
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = body
        responses.append(resp)
    client.get.side_effect = responses
    return client


# ── mapping ───────────────────────────────────────────────────────────────────


def test_fetch_recent_maps_fields_to_article():
    """A listing result becomes an Article with the documented field mapping."""
    client = _make_client([_page([_result()])])

    articles = fetch_recent(n=1, client=client)

    assert len(articles) == 1
    article = articles[0]
    assert article.url == "https://example.org/outbreak-1"
    assert article.title == "H5N1 avian flu detected in Cantabria"
    assert article.source == "padiweb"
    assert article.scraped_at.year == 2026


def test_content_uses_full_source_text_not_the_truncated_snippet():
    """Content comes from source_text (full body), never the ~250-char snippet."""
    client = _make_client([_page([_result()])])

    article = fetch_recent(n=1, client=client)[0]

    assert "Le Gouvernement de Cantabrie" in article.content
    assert article.content != _result()["text"]


def test_content_falls_back_to_snippet_when_source_text_missing():
    """When source_text is null, the text snippet is used instead of dropping the article."""
    client = _make_client([_page([_result(source_text=None)])])

    article = fetch_recent(n=1, client=client)[0]

    assert "H5N1 avian flu in Santona" in article.content


def test_lang_derives_from_source_lang_lowercased():
    """Lang is the original document language from source_lang, lower-cased."""
    client = _make_client([_page([_result(source_lang="ZH-CN")])])

    assert fetch_recent(n=1, client=client)[0].lang == "zh-cn"


def test_lang_falls_back_to_lang_field_then_defaults_to_en():
    """Null source_lang falls back to the lang field; both null defaults to 'en'."""
    with_lang = _make_client([_page([_result(source_lang=None, lang="IT")])])

    article = fetch_recent(n=1, client=with_lang)[0]
    assert article.lang == "it"

    neither = _make_client([_page([_result(source_lang=None, lang=None)])])
    assert fetch_recent(n=1, client=neither)[0].lang == "en"


# ── robustness ────────────────────────────────────────────────────────────────


def test_results_missing_a_url_are_skipped():
    """A result with no url cannot be deduplicated or read — it is skipped."""
    client = _make_client([_page([_result(url=""), _result(url="https://ok")])])

    articles = fetch_recent(n=10, client=client)

    assert [a.url for a in articles] == ["https://ok"]


def test_results_missing_a_title_are_skipped():
    """A result with no title is not a usable article."""
    client = _make_client([_page([_result(title=""), _result(url="https://ok")])])

    articles = fetch_recent(n=10, client=client)

    assert [a.url for a in articles] == ["https://ok"]


def test_results_with_no_usable_text_are_skipped():
    """Neither source_text nor text present means nothing for the LLM to read."""
    client = _make_client([_page([_result(source_text=None, text=""), _result(url="https://ok")])])

    articles = fetch_recent(n=10, client=client)

    assert [a.url for a in articles] == ["https://ok"]


def test_fetch_recent_stops_at_n():
    """fetch_recent never returns more than n articles even when a page has more."""
    results = [_result(url=f"https://example.org/{i}") for i in range(10)]
    client = _make_client([_page(results)])

    articles = fetch_recent(n=3, client=client)

    assert len(articles) == 3


def test_fetch_recent_paginates_until_n_reached():
    """A short first page is followed via the next link rather than truncating the run."""
    page1 = _page(
        [_result(url="https://a")], next_url="https://padi-web.cirad.fr/en/articles/api/?page=2"
    )
    page2 = _page([_result(url="https://b")])
    client = _make_client([page1, page2])

    articles = fetch_recent(n=2, client=client)

    assert [a.url for a in articles] == ["https://a", "https://b"]
    assert client.get.call_count == 2


def test_pagination_advances_the_page_parameter():
    """Page 2 must be requested as ``page=2`` — the API silently ignores ``skip``.

    Live check 2026-12-22: ``skip=0`` and ``skip=5`` return an identical first page,
    so a skip-based loop would re-read page 1 forever.
    """
    page1 = _page([_result(url="https://a")], next_url="https://x/?page=2")
    page2 = _page([_result(url="https://b")])
    client = _make_client([page1, page2])

    fetch_recent(n=2, client=client)

    first_url = client.get.call_args_list[0].args[0]
    second_url = client.get.call_args_list[1].args[0]
    assert "page=1" in first_url
    assert "page=2" in second_url
    assert "skip=" not in first_url + second_url


def test_fetch_recent_stops_when_next_is_null():
    """No next link means the listing is exhausted; no further request is made."""
    client = _make_client([_page([_result(url="https://a")])])

    articles = fetch_recent(n=50, client=client)

    assert len(articles) == 1
    assert client.get.call_count == 1


def test_fetch_recent_raises_on_http_error():
    """A server error propagates so the pipeline can log and skip the source."""
    client = MagicMock()
    resp = MagicMock()
    resp.raise_for_status.side_effect = httpx.HTTPStatusError(
        "500 Server Error", request=MagicMock(), response=MagicMock()
    )
    client.get.return_value = resp

    with pytest.raises(httpx.HTTPStatusError):
        fetch_recent(n=5, client=client)


def test_request_orders_by_published_at_descending():
    """Newest articles first — the API default, but asserted so it cannot regress."""
    client = _make_client([_page([_result()])])

    fetch_recent(n=1, client=client)

    url = client.get.call_args.args[0]
    assert "ordering=-published_at" in url


def test_lang_filter_is_passed_to_the_api():
    """An explicit lang narrows the listing server-side."""
    client = _make_client([_page([_result()])])

    fetch_recent(n=1, lang="fr", client=client)

    url = client.get.call_args.args[0]
    assert "lang=fr" in url
