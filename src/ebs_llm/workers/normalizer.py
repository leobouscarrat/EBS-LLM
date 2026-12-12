"""Normalization stage worker: ``'extracted'`` → ``'scored'``."""

import logging
from typing import ClassVar

from ..extractor.grounding import is_grounded
from ..extractor.normalizer.disease import normalize_disease
from ..extractor.normalizer.geo import normalize_location
from ..schemas import NormalizedEpiEvent
from .base import BaseWorker

logger = logging.getLogger(__name__)


class NormalizerWorker(BaseWorker):
    """Normalize disease/location names and flag values not grounded in the source."""

    input_stage: ClassVar[str] = "extracted"
    output_stage: ClassVar[str | None] = "scored"

    def process(self, payload: dict) -> dict | None:
        """Enrich every event with normalizer ids and grounding flags.

        Args:
            payload: ``'extracted'`` payload.

        Returns:
            The ``'scored'`` payload whose ``events`` are
            ``NormalizedEpiEvent.model_dump()`` dicts (adds ``disease_id``,
            ``country_code``, ``disease_grounded``, ``location_grounded``).
        """
        source_text = payload["title"] + " " + payload["content"][:3000]
        normalized = []

        for event in payload.get("events", []):
            disease_id, _ = normalize_disease(event["disease"])
            country_code, _ = normalize_location(event["location"])
            disease_grounded = is_grounded(event["disease"], source_text)
            location_grounded = is_grounded(event["location"], source_text)
            if not disease_grounded:
                logger.warning("Ungrounded disease: %r", event["disease"])
            if not location_grounded:
                logger.warning("Ungrounded location: %r", event["location"])

            normalized.append(
                NormalizedEpiEvent(
                    **event,
                    disease_id=disease_id,
                    country_code=country_code,
                    disease_grounded=disease_grounded,
                    location_grounded=location_grounded,
                ).model_dump()
            )

        logger.info("NORMALIZED %d event(s)", len(normalized))
        return {**payload, "events": normalized}
