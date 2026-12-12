"""Extraction stage worker: ``'filtered'`` → ``'extracted'``."""

import logging
from typing import ClassVar

from ..extractor.event import extract_events
from ..schemas import Article
from .base import BaseWorker

logger = logging.getLogger(__name__)


class ExtractorWorker(BaseWorker):
    """Extract structured EpiEvents from each relevant article.

    FSD deduplication is stubbed here (``fsd_is_duplicate=False``) until the
    FSD ticket lands its pre-extraction check; the payload fields are already
    in place so downstream stages need no change when it does.
    """

    input_stage: ClassVar[str] = "filtered"
    output_stage: ClassVar[str | None] = "extracted"

    def process(self, payload: dict) -> dict | None:
        """Run the LLM extractor and attach the events to the payload.

        Args:
            payload: ``'filtered'`` payload.

        Returns:
            The ``'extracted'`` payload with ``events`` (``EpiEvent.model_dump()``
            dicts) and the ``fsd_*`` verdict fields. Duplicates carry no events.
        """
        article = Article(**payload)
        events = extract_events(article)

        fsd_is_duplicate = False
        fsd_sim = 0.0
        fsd_nearest_url: str | None = None

        if fsd_is_duplicate:
            events = []
            logger.info("DUPLICATE (cosine=%.2f) — events discarded", fsd_sim)

        logger.info("EXTRACTED %d event(s) from %s", len(events), article.title[:70])
        return {
            **payload,
            "events": [event.model_dump() for event in events],
            "fsd_is_duplicate": fsd_is_duplicate,
            "fsd_sim": fsd_sim,
            "fsd_nearest_url": fsd_nearest_url,
        }
