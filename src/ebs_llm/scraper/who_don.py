"""WHO Disease Outbreak News (DON) scraper.

Listing: JSON API at /api/emergencies/diseaseoutbreaknews
Article: HTML page, content in .don-content, date in .date
"""

import logging
from datetime import UTC, datetime

import httpx
from bs4 import BeautifulSoup

from ..schemas import Article

logger = logging.getLogger(__name__)

_BASE_URL = "https://www.who.int"
_LIST_API = (
    "/api/emergencies/diseaseoutbreaknews"
    "?sf_provider=dynamicProvider372"
    "&sf_culture=en"
    "&$orderby=PublicationDateAndTime%20desc"
    "&$select=Title,ItemDefaultUrl,PublicationDateAndTime"
    "&$top={top}"
    "&$skip={skip}"
)
_HEADERS = {"User-Agent": "ebs-llm-research/0.1 (academic; contact: research@example.com)"}


def _fetch_listing(client: httpx.Client, top: int, skip: int) -> list[dict]:
    """Fetch one page of article metadata from the WHO DON JSON API.

    Args:
        client: Shared ``httpx.Client`` instance.
        top: Maximum number of items to retrieve (``$top`` parameter).
        skip: Number of items to skip for pagination (``$skip`` parameter).

    Returns:
        List of raw metadata dicts from the API ``value`` array.

    Raises:
        httpx.HTTPStatusError: If the API returns a non-2xx status code.
    """
    url = _BASE_URL + _LIST_API.format(top=top, skip=skip)
    resp = client.get(url, headers=_HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json().get("value", [])


def _fetch_article(client: httpx.Client, item: dict) -> Article | None:
    """Fetch and parse a single WHO DON article page.

    Downloads the HTML page for the given listing item, extracts the title,
    main text content from ``.don-content``, and publication date.

    Args:
        client: Shared ``httpx.Client`` instance.
        item: Metadata dict from the WHO DON listing API (must contain
            ``ItemDefaultUrl``, ``Title``, and optionally
            ``PublicationDateAndTime``).

    Returns:
        An ``Article`` object if the page was successfully fetched and parsed,
        or ``None`` if the URL is missing, the request failed, or no content
        was found in ``.don-content``.
    """
    path = item.get("ItemDefaultUrl", "")
    if not path:
        return None

    # Articles are under /emergencies/disease-outbreak-news/item/<slug>
    # The API returns paths like /2026-DON596 — build the full item URL
    slug = path.lstrip("/")
    url = f"{_BASE_URL}/emergencies/disease-outbreak-news/item/{slug}"

    try:
        resp = client.get(url, headers=_HEADERS, timeout=30, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError as e:
        logger.warning("Failed to fetch %s: %s", url, e)
        return None

    soup = BeautifulSoup(resp.text, "html.parser")

    # Title
    h1 = soup.find("h1")
    title = h1.get_text(strip=True) if h1 else item.get("Title", "")

    # Content
    content_el = soup.select_one(".don-content")
    if content_el is None:
        logger.warning("No .don-content found at %s", url)
        return None
    content = content_el.get_text(separator="\n", strip=True)
    if not content:
        return None

    # Date — prefer API date, fall back to page
    raw_date = item.get("PublicationDateAndTime", "")
    if raw_date:
        scraped_at = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
    else:
        date_el = soup.select_one(".date, .timestamp")
        scraped_at = datetime.now(UTC)
        if date_el:
            try:
                from dateutil import parser as dateparser

                scraped_at = dateparser.parse(date_el.get_text(strip=True))
            except Exception:
                pass

    return Article(
        url=url,
        source="who_don",
        title=title,
        content=content,
        lang="en",
        scraped_at=scraped_at,
    )


def fetch_recent(n: int = 20) -> list[Article]:
    """Fetch the N most recent WHO DON articles.

    Args:
        n: Number of articles to retrieve (default 20).

    Returns:
        List of Article objects, most recent first.
    """
    articles: list[Article] = []
    batch = 10

    with httpx.Client() as client:
        skip = 0
        while len(articles) < n:
            items = _fetch_listing(client, top=min(batch, n - len(articles)), skip=skip)
            if not items:
                break
            for item in items:
                article = _fetch_article(client, item)
                if article:
                    articles.append(article)
                    logger.info("Fetched: %s", article.title[:70])
            skip += len(items)
            if len(items) < batch:
                break  # no more pages

    return articles
