"""Extraction stage worker: ``'filtered'`` → ``'extracted'``."""

import logging
from typing import ClassVar

from ..extractor.event import extract_events
from ..novelty.fsd import get_fsd_index
from ..schemas import Article
from .base import BaseWorker

logger = logging.getLogger(__name__)


class ExtractorWorker(BaseWorker):
    """Extract structured EpiEvents from each relevant article.

    The FSD deduplication check runs here (SPEC §3.1, issue #15): the article is
    compared against previously indexed ones before extraction. The verdict is
    attached to the payload as ``fsd_is_duplicate`` / ``fsd_sim`` /
    ``fsd_nearest_url`` so :class:`ScorerWorker` can cap the novelty score and
    skip the KB lookup without re-querying the index.
    """

    input_stage: ClassVar[str] = "filtered"
    output_stage: ClassVar[str | None] = "extracted"

    def process(self, payload: dict) -> dict | None:
        """Check for near-duplicates, then run the LLM extractor.

        Args:
            payload: ``'filtered'`` payload.

        Returns:
            The ``'extracted'`` payload with ``events`` (``EpiEvent.model_dump()``
            dicts) and the ``fsd_*`` verdict fields. Duplicates keep their
            events — the scorer decides not to use them.
        """
        article = Article(**payload)

        source_text = article.title + " " + article.content[:3000]
        fsd_is_duplicate, fsd_sim, fsd_nearest_url = get_fsd_index().query(source_text)
        if fsd_is_duplicate:
            logger.info(
                "DUPLICATE (cosine=%.2f) of %s — novelty will be capped",
                fsd_sim,
                fsd_nearest_url,
            )

        events = extract_events(article)
        logger.info("EXTRACTED %d event(s) from %s", len(events), article.title[:70])
        return {
            **payload,
            "events": [event.model_dump() for event in events],
            "fsd_is_duplicate": fsd_is_duplicate,
            "fsd_sim": fsd_sim,
            "fsd_nearest_url": fsd_nearest_url,
        }
