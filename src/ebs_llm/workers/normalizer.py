"""Normalizer worker: 'extracted' -> 'scored'.

Normalizes disease names, locations, and checks grounding for each event.
"""

import logging

from ..extractor.grounding import is_grounded
from ..extractor.normalizer.disease import normalize_disease
from ..extractor.normalizer.geo import normalize_location
from ..schemas import Article, EpiEvent, NormalizedEpiEvent
from .base import BaseWorker

logger = logging.getLogger(__name__)


class NormalizerWorker(BaseWorker):
    """Normalize events: disease IDs, country codes, grounding checks.

    Replaces the raw events list with NormalizedEpiEvent dicts.
    """

    input_stage = "extracted"
    output_stage = "scored"

    def process(self, payload: dict) -> dict | None:
        """Normalize each event and return scored payload.

        Args:
            payload: Extracted payload with events list.

        Returns:
            Scored payload with normalized events (disease_id, country_code,
            grounding flags).
        """
        # Validate required article fields — raises ValidationError if missing,
        # which run_one() catches and marks as error with a clear message.
        article = Article(
            url=payload["url"],
            source=payload["source"],
            title=payload["title"],
            content=payload["content"],
            lang=payload.get("lang", "en"),
            scraped_at=payload["scraped_at"],
        )
        source_text = article.title + " " + article.content[:3000]
        raw_events = [EpiEvent(**e) for e in payload.get("events", [])]

        normalized = []
        for event in raw_events:
            disease_id, _ = normalize_disease(event.disease)
            country_code, _ = normalize_location(event.location)
            disease_grounded = is_grounded(event.disease, source_text)
            location_grounded = is_grounded(event.location, source_text)

            if not disease_grounded:
                logger.warning("Ungrounded disease: %r", event.disease)
            if not location_grounded:
                logger.warning("Ungrounded location: %r", event.location)

            norm_event = NormalizedEpiEvent(
                **event.model_dump(),
                disease_id=disease_id,
                country_code=country_code,
                disease_grounded=disease_grounded,
                location_grounded=location_grounded,
            )
            normalized.append(norm_event.model_dump())

        return {
            **payload,
            "events": normalized,
        }
