"""Relevance filter worker: 'scraped' -> 'filtered'.

Calls the LLM relevance filter and drops articles below the interest threshold.
"""

import logging

from ..config import config
from ..relevance.filter import score_article
from ..schemas import Article
from .base import BaseWorker

logger = logging.getLogger(__name__)


class RelevanceWorker(BaseWorker):
    """Score articles for epidemiological relevance.

    Articles below ``config.interest_threshold`` are dropped (process returns None).
    """

    input_stage = "scraped"
    output_stage = "filtered"

    def process(self, payload: dict) -> dict | None:
        """Score an article and return filtered payload or None if below threshold.

        Args:
            payload: Scraped article payload with url, source, title, content, lang, scraped_at.

        Returns:
            Filtered payload with added score_interest, relevant, interest_justification,
            or None if the score is below the interest threshold.
        """
        article = Article(**payload)
        rel = score_article(article)

        if rel.score < config.interest_threshold:
            logger.info(
                "DROP %s (interest=%.2f < %.2f)",
                article.url,
                rel.score,
                config.interest_threshold,
            )
            return None

        return {
            **payload,
            "score_interest": rel.score,
            "relevant": rel.relevant,
            "interest_justification": rel.justification,
        }
