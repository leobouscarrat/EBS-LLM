"""Scoring stage worker: ``'scored'`` → terminal (DB persist, KB update, FSD add)."""

import logging
from datetime import datetime
from typing import ClassVar

from ..config import config
from ..db import get_connection
from ..novelty.fsd import get_fsd_index
from ..novelty.scorer import article_novelty_score, final_score, update_kb
from ..schemas import Article, EpiEvent, NormalizedEpiEvent, NoveltyResult
from .base import BaseWorker

logger = logging.getLogger(__name__)

_SAVE_ARTICLE_SQL = """
INSERT OR IGNORE INTO articles
   (url, source, title, content, lang, scraped_at,
    score_interest, score_novelty, score_final, processed_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_SAVE_EVENT_SQL = """
INSERT INTO events
   (article_id, disease, disease_id, location, country_code,
    date_start, population, epi_status, extracted_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _to_article(payload: dict) -> Article:
    """Rebuild the ``Article`` from a queue payload.

    Args:
        payload: Any payload derived from a ``'scraped'`` one.

    Returns:
        The ``Article`` for the article this payload describes.
    """
    return Article(**{k: payload[k] for k in Article.model_fields if k in payload})


def _to_events(payload: dict) -> list[NormalizedEpiEvent]:
    """Rebuild ``NormalizedEpiEvent`` objects from a queue payload.

    ``NormalizedEpiEvent`` inherits every ``EpiEvent`` key, so it accepts both
    ``'extracted'`` and ``'scored'`` event dicts.

    Args:
        payload: ``'scored'`` payload.

    Returns:
        The normalized events (empty list when the article had none).
    """
    return [NormalizedEpiEvent(**event) for event in payload.get("events", [])]


class ScorerWorker(BaseWorker):
    """Score novelty, compute the final score, persist, update the KB and the FSD index.

    Terminal stage: it enqueues nothing. FSD writes are buffered per item and
    flushed once at the end of :meth:`run_all` (ADR-002 — FSD save batching).
    """

    input_stage: ClassVar[str] = "scored"
    output_stage: ClassVar[str | None] = None
    _needs_finalize: ClassVar[bool] = True

    def __init__(self, db_path: str | None = None) -> None:
        """Bind the worker to a database and reset the FSD batch buffer."""
        super().__init__(db_path)
        self._fsd = None
        self._fsd_added = 0

    # ── Stage logic ───────────────────────────────────────────────────────────

    def process(self, payload: dict) -> dict | None:
        """Score, persist and index one article.

        Args:
            payload: ``'scored'`` payload.

        Returns:
            Always ``None`` — this is the terminal stage.
        """
        article = _to_article(payload)
        events = _to_events(payload)
        score_interest = payload["score_interest"]

        if payload.get("fsd_is_duplicate"):
            sim = payload.get("fsd_sim", 0.0)
            novelty = NoveltyResult(
                score=config.fsd_duplicate_score,
                reason=(
                    f"Near-duplicate article (cosine={sim:.2f} ≥ {config.fsd_threshold})"
                    f" of: {payload.get('fsd_nearest_url')}"
                ),
            )
            logger.info("DUPLICATE (cosine=%.2f) — KB lookup skipped", sim)
        else:
            novelty = article_novelty_score(events, db_path=self.db_path)

        score_fin = final_score(score_interest=score_interest, score_novelty=novelty.score)
        article_id = self._persist(article, score_interest, novelty.score, score_fin, events)

        if events and not payload.get("fsd_is_duplicate"):
            update_kb(events, db_path=self.db_path)

        source_text = article.title + " " + article.content[:3000]
        self._fsd_add(source_text, article.url)

        logger.info(
            "SCORED %s interest=%.2f novelty=%.2f final=%.2f events=%d",
            article.title[:70],
            score_interest,
            novelty.score,
            score_fin,
            len(events) if article_id else 0,
        )
        return None

    # ── Persistence ───────────────────────────────────────────────────────────

    def _persist(
        self,
        article: Article,
        score_interest: float,
        score_novelty: float,
        score_fin: float,
        events: list[EpiEvent],
    ) -> int:
        """Store the article and its events in one transaction.

        Events are only written when the article row was actually inserted —
        an ``INSERT OR IGNORE`` on an already-known URL yields ``lastrowid`` 0,
        which would otherwise create orphan events under ``article_id=0``.

        Args:
            article: Article to store.
            score_interest: Relevance score.
            score_novelty: Novelty score.
            score_fin: Weighted final score.
            events: Normalized events extracted from the article.

        Returns:
            The inserted article id, or 0 if the URL was already stored.
        """
        scraped_at = article.scraped_at
        scraped_at_str = (
            scraped_at.isoformat() if isinstance(scraped_at, datetime) else str(scraped_at)
        )
        with get_connection(self.db_path) as conn:
            cur = conn.execute(
                _SAVE_ARTICLE_SQL,
                (
                    article.url,
                    article.source,
                    article.title,
                    article.content,
                    article.lang,
                    scraped_at_str,
                    score_interest,
                    score_novelty,
                    score_fin,
                    datetime.utcnow().isoformat(),
                ),
            )
            article_id = cur.lastrowid or 0
            if article_id and events:
                now = datetime.utcnow().isoformat()
                conn.executemany(
                    _SAVE_EVENT_SQL,
                    [
                        (
                            article_id,
                            e.disease,
                            e.disease_id,
                            e.location,
                            e.country_code,
                            e.date_start,
                            e.population,
                            e.epi_status,
                            now,
                        )
                        for e in events
                    ],
                )
        return article_id

    # ── FSD batching ──────────────────────────────────────────────────────────

    def _fsd_add(self, text: str, article_id: object) -> None:
        """Buffer an FSD index addition (persisted once per batch, in :meth:`finalize`)."""
        if self._fsd is None:
            self._fsd = get_fsd_index()
        self._fsd.add(text, article_id)
        self._fsd_added += 1

    def finalize(self) -> None:
        """Persist the FSD index once after the batch; no-op if nothing was added."""
        if self._fsd is not None and self._fsd_added:
            self._fsd.save()
            logger.info("FSD index saved (%d new vector(s)).", self._fsd_added)
