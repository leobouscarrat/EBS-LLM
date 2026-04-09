"""Event extractor worker: 'filtered' -> 'extracted'.

Calls the LLM event extractor and adds FSD stub fields.
"""

import logging

from ..extractor.event import extract_events
from ..schemas import Article
from .base import BaseWorker

logger = logging.getLogger(__name__)


class ExtractorWorker(BaseWorker):
    """Extract epidemiological events from filtered articles.

    Adds FSD stub fields (fsd_is_duplicate, fsd_sim, fsd_nearest_url) that
    will be populated by a real FSD check in a future version.
    """

    input_stage = "filtered"
    output_stage = "extracted"

    def process(self, payload: dict) -> dict | None:
        """Extract events and return extracted payload with FSD stubs.

        Args:
            payload: Filtered payload with article fields + score_interest.

        Returns:
            Extracted payload with events list and FSD stub fields.
        """
        article = Article(
            url=payload["url"],
            source=payload["source"],
            title=payload["title"],
            content=payload["content"],
            lang=payload.get("lang", "en"),
            scraped_at=payload["scraped_at"],
        )
        events = extract_events(article)

        return {
            **payload,
            "events": [e.model_dump() for e in events],
            "fsd_is_duplicate": False,
            "fsd_sim": 0.0,
            "fsd_nearest_url": None,
        }
