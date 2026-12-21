"""Relevance stage worker: ``'scraped'`` → ``'filtered'``."""

import logging
from typing import ClassVar

from ..config import config
from ..relevance.filter import score_article
from ..schemas import Article
from .base import BaseWorker

logger = logging.getLogger(__name__)


class RelevanceWorker(BaseWorker):
    """Score each scraped article for EBS interest; drop the ones below threshold."""

    input_stage: ClassVar[str] = "scraped"
    output_stage: ClassVar[str | None] = "filtered"

    def process(self, payload: dict) -> dict | None:
        """Annotate the article with its interest score, or drop it.

        Args:
            payload: ``'scraped'`` payload (``url``, ``source``, ``title``, …).

        Returns:
            The ``'filtered'`` payload, or ``None`` when
            ``score < config.interest_threshold`` (article skipped — the
            novelty stage is never reached, SPEC §2.4).
        """
        article = Article(**payload)
        result = score_article(article)
        if result.score < config.interest_threshold:
            logger.info("DROP (interest=%.2f) %s", result.score, article.title[:70])
            return None

        logger.info("KEEP (interest=%.2f) %s", result.score, article.title[:70])
        return {
            **payload,
            "score_interest": result.score,
            "relevant": result.relevant,
            "interest_justification": result.justification,
        }
