"""PADI-web scraper (Platform for Automated Detection of Animal disease Information).

Listing: JSON API at ``/en/articles/api/``, no authentication, no API key.

The listing carries everything needed for an ``Article``:

``url``         the real publisher URL (also the dedup key)
``title``       the headline
``source_text`` the **full** article body in the original language
``text``        a ~250-char snippet — never enough for extraction, used only as a fallback
``source_lang`` the original document language (e.g. ``FR``, ``ZH-CN``)
``published_at`` ISO 8601 publication timestamp

PADI-web replaces MedISys/EMM as the multilingual source for issue #16 — the EMM
Newsbrief was discontinued upstream and MedISys is being phased out, leaving no
public article-level feed (see the issue thread for the probe results).
"""

import logging

import httpx

from ..schemas import Article

logger = logging.getLogger(__name__)

_BASE_URL = "https://padi-web.cirad.fr"
_LIST_API = "/en/articles/api/"
_HEADERS = {"User-Agent": "ebs-llm-research/0.1 (academic; contact: research@example.com)"}

# The server caps results per page at 100 regardless of what we ask for.
_PAGE_SIZE = 100


def _language(result: dict) -> str:
    """Return the article's original language, lower-cased.

    Args:
        result: One listing result.

    Returns:
        ``source_lang`` (the original document language) when present, else the
        ``lang`` field, else ``"en"`` — PADI-web leaves both null for some rows.
    """
    for key in ("source_lang", "lang"):
        value = result.get(key)
        if value:
            return str(value).lower()
    return "en"


def _content(result: dict) -> str:
    """Return the article body, preferring the full original text.

    Args:
        result: One listing result.

    Returns:
        ``source_text`` (full body) when non-empty, else the ``text`` snippet,
        else an empty string signalling the row is unusable.
    """
    for key in ("source_text", "text"):
        value = result.get(key)
        if value and str(value).strip():
            return str(value).strip()
    return ""


def _to_article(result: dict) -> Article | None:
    """Map one listing result to an ``Article``.

    Args:
        result: One listing result from the PADI-web API.

    Returns:
        The ``Article``, or ``None`` when the row lacks a url, a title, or any
        usable text — such a row cannot be deduplicated, cited, or read.
    """
    url = str(result.get("url") or "").strip()
    title = str(result.get("title") or "").strip()
    content = _content(result)
    if not url or not title or not content:
        return None

    scraped_at = result.get("published_at")
    article = Article(
        url=url,
        source="padiweb",
        title=title,
        content=content,
        lang=_language(result),
    )
    if scraped_at:
        try:
            article.scraped_at = article.scraped_at.__class__.fromisoformat(str(scraped_at))
        except ValueError:
            logger.warning("Unparseable published_at %r for %s — using now()", scraped_at, url)
    return article


def _page_url(page: int, lang: str | None) -> str:
    """Build one listing page URL.

    PADI-web ignores DRF's ``skip`` offset (both ``skip=0`` and ``skip=5`` return
    page 1 verbatim), so pagination must use ``page=`` — verified live 2026-12-22.

    Args:
        page: 1-based page number.
        lang: Optional language filter passed through to the API.

    Returns:
        Absolute URL for that page of the listing.
    """
    url = f"{_BASE_URL}{_LIST_API}?per_page={_PAGE_SIZE}&ordering=-published_at&page={page}"
    if lang:
        url += f"&lang={lang}"
    return url


def fetch_recent(
    n: int = 20, lang: str | None = None, client: httpx.Client | None = None
) -> list[Article]:
    """Fetch the N most recent PADI-web articles.

    Args:
        n: Number of usable articles to retrieve.
        lang: Optional PADI-web language filter (e.g. ``"fr"``).
        client: Optional pre-built ``httpx.Client`` (injected by tests). A new
            client is created and closed when omitted.

    Returns:
        Up to ``n`` articles, newest first.

    Raises:
        httpx.HTTPStatusError: If the listing API returns a non-2xx status. The
            caller decides whether that aborts the run (single source) or just
            skips this source (``--source all``).
    """
    articles: list[Article] = []
    own_client = client is None
    client = client or httpx.Client()

    try:
        page = 1
        while len(articles) < n:
            resp = client.get(_page_url(page, lang), headers=_HEADERS, timeout=30)
            resp.raise_for_status()
            body = resp.json()
            results = body.get("results") or []
            if not results:
                break

            for result in results:
                article = _to_article(result)
                if article is None:
                    continue
                articles.append(article)
                logger.info("Fetched padiweb: %s", article.title[:70])
                if len(articles) >= n:
                    break

            if not body.get("next"):
                break
            page += 1
    finally:
        if own_client:
            client.close()

    return articles
