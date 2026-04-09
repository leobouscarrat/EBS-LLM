"""Scorer worker: 'scored' -> terminal (DB persist + KB update).

Computes final scores, persists articles and events to the database,
and updates the Knowledge Base.
"""

import logging
from datetime import UTC, datetime

from ..db import get_connection
from ..novelty.fsd import get_fsd_index
from ..novelty.scorer import article_novelty_score, final_score, update_kb
from ..schemas import NormalizedEpiEvent, NoveltyResult
from .base import BaseWorker

logger = logging.getLogger(__name__)


class ScorerWorker(BaseWorker):
    """Compute novelty + final scores, persist to DB, update KB.

    This is the terminal worker: ``output_stage`` is None.
    """

    input_stage = "scored"
    output_stage = None

    def process(self, payload: dict) -> dict | None:
        """Score, persist, and update KB for one article.

        Args:
            payload: Scored payload with normalized events, FSD fields, and score_interest.

        Returns:
            None (terminal worker -- no downstream enqueue).
        """
        events = [NormalizedEpiEvent(**e) for e in payload.get("events", [])]
        fsd_is_duplicate = payload.get("fsd_is_duplicate", False)
        score_interest = payload["score_interest"]

        # Novelty scoring
        if fsd_is_duplicate:
            sim = payload.get("fsd_sim", 0.0)
            nearest = payload.get("fsd_nearest_url", "")
            novelty = NoveltyResult(
                score=0.05,
                reason=f"Near-duplicate (cosine={sim:.2f}) of: {nearest}",
            )
            logger.info("DUPLICATE (cosine=%.2f) -- KB lookup skipped", sim)
        else:
            novelty = article_novelty_score(events, db_path=self.db_path)

        score_fin = final_score(score_interest=score_interest, score_novelty=novelty.score)

        logger.info(
            "interest=%.2f novelty=%.2f final=%.2f events=%d",
            score_interest,
            novelty.score,
            score_fin,
            len(events),
        )

        # Persist to DB
        with get_connection(self.db_path) as conn:
            article_id = _save_article(conn, payload, score_interest, novelty.score, score_fin)
            if article_id is not None and events:
                _save_events(conn, article_id, events)

        # Update KB (only for non-duplicates)
        if events and not fsd_is_duplicate:
            update_kb(events, db_path=self.db_path)

        # Add to FSD index (batch-saved at end of run_all)
        source_text = payload["title"] + " " + payload["content"][:3000]
        get_fsd_index().add(source_text, payload["url"])

        return None

    def run_all(self) -> int:
        """Drain the scored queue, then flush the FSD index to disk once."""
        count = super().run_all()
        get_fsd_index().save()
        return count


def _save_article(
    conn,
    payload: dict,
    score_interest: float,
    score_novelty: float,
    score_final: float,
) -> int | None:
    """Persist a processed article to the database (INSERT OR IGNORE).

    Args:
        conn: Open SQLite connection.
        payload: The article payload dict.
        score_interest: Relevance score from the LLM filter.
        score_novelty: Novelty score from the KB scorer.
        score_final: Weighted final score.

    Returns:
        The new ``lastrowid`` if the row was inserted, ``None`` if the URL
        already existed (``rowcount == 0``). Callers must check the return
        value before linking child rows to avoid event-corruption on re-runs.
    """
    cur = conn.execute(
        """INSERT OR IGNORE INTO articles
           (url, source, title, content, lang, scraped_at,
            score_interest, score_novelty, score_final, processed_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            payload["url"],
            payload["source"],
            payload["title"],
            payload["content"],
            payload.get("lang", "en"),
            payload["scraped_at"],
            score_interest,
            score_novelty,
            score_final,
            datetime.now(tz=UTC).isoformat(),
        ),
    )
    return cur.lastrowid if cur.rowcount > 0 else None


def _save_events(conn, article_id: int, events: list[NormalizedEpiEvent]) -> None:
    """Persist extracted epidemiological events linked to a stored article.

    Args:
        conn: Open SQLite connection.
        article_id: Primary key of the parent article row.
        events: List of NormalizedEpiEvent objects to insert.
    """
    now = datetime.now(tz=UTC).isoformat()
    for e in events:
        conn.execute(
            """INSERT INTO events
               (article_id, disease, disease_id, location, country_code,
                date_start, population, epi_status, extracted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
            ),
        )
