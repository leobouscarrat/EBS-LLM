"""Scrapers for external disease-outbreak news sources.

``SOURCES`` is the single registry the CLI and pipeline resolve source names
against; adding a source means adding one entry here, nothing else.
"""

from collections.abc import Callable

from ..schemas import Article
from . import padiweb, who_don

#: Source name → callable returning ``list[Article]``. Every callable accepts
#: ``n`` as its article-count keyword, so the pipeline can drive them uniformly.
SOURCES: dict[str, Callable[..., list[Article]]] = {
    "who_don": who_don.fetch_recent,
    "padiweb": padiweb.fetch_recent,
}


def fetch(source: str, n: int = 20, **kwargs: object) -> list[Article]:
    """Fetch recent articles from one named source.

    Args:
        source: A key of :data:`SOURCES` (e.g. ``"who_don"``, ``"padiweb"``).
        n: Number of articles to retrieve.
        **kwargs: Passed through to the source's scraper.

    Returns:
        The source's articles, newest first.

    Raises:
        KeyError: If ``source`` is not registered — a typo must fail loudly
            rather than silently produce an empty run.
    """
    if source not in SOURCES:
        raise KeyError(f"Unknown source {source!r}. Registered: {', '.join(sorted(SOURCES))}")
    return SOURCES[source](n=n, **kwargs)
