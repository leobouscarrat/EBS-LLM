"""End-to-end pipeline: scrape → filter → extract → score → store.

Entry point: ``ebs-run`` (see pyproject.toml).
"""

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from .config import config
from .db import get_connection, init_db
from .extractor.event import extract_events
from .extractor.grounding import is_grounded
from .extractor.normalizer.disease import normalize_disease
from .extractor.normalizer.geo import normalize_location
from .novelty.fsd import get_fsd_index
from .novelty.scorer import article_novelty_score, final_score, update_kb
from .queue import dequeue, enqueue, init_queue, mark_done, mark_error
from .relevance.filter import score_article
from .schemas import Article, NormalizedEpiEvent, NoveltyResult
from .scraper.who_don import fetch_recent

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def _save_article(
    conn,
    article: Article,
    score_interest: float,
    score_novelty: float,
    score_fin: float,
) -> int:
    """Persist a processed article to the database (INSERT OR IGNORE).

    Args:
        conn: Open SQLite connection (must be inside a transaction or context manager).
        article: The article to store.
        score_interest: Relevance score from the LLM filter.
        score_novelty: Novelty score from the KB scorer.
        score_fin: Weighted final score.

    Returns:
        The ``lastrowid`` of the inserted row (0 if the URL already existed).
    """
    cur = conn.execute(
        """INSERT OR IGNORE INTO articles
           (url, source, title, content, lang, scraped_at,
            score_interest, score_novelty, score_final, processed_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            article.url,
            article.source,
            article.title,
            article.content,
            article.lang,
            article.scraped_at.isoformat(),
            score_interest,
            score_novelty,
            score_fin,
            datetime.utcnow().isoformat(),
        ),
    )
    return cur.lastrowid


def _save_events(conn, article_id: int, events) -> None:
    """Persist extracted epidemiological events linked to a stored article.

    Args:
        conn: Open SQLite connection (must be inside a transaction or context manager).
        article_id: Primary key of the parent article row.
        events: Iterable of ``EpiEvent`` objects to insert.
    """
    now = datetime.utcnow().isoformat()
    for e in events:
        conn.execute(
            """INSERT INTO events
               (article_id, disease, disease_id, location, country_code,
                date_start, population, epi_status, extracted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                article_id,
                e.disease,
                getattr(e, "disease_id", None),
                e.location,
                getattr(e, "country_code", None),
                e.date_start,
                e.population,
                e.epi_status,
                now,
            ),
        )


def _process_article(article: Article, fsd, results: list) -> None:
    """Run one article through the full pipeline (filter → extract → score → store).

    Args:
        article: The article to process.
        fsd: The process-wide FSD index.
        results: Accumulator list — a result dict is appended on success.
    """
    logger.info("--- %s", article.title[:70])

    # Step 1: relevance filter
    rel = score_article(article)
    if rel.score < config.interest_threshold:
        logger.info("  SKIP (interest=%.2f < %.2f)", rel.score, config.interest_threshold)
        return

    # Step 2: event extraction
    events = extract_events(article)

    # Step 2b: normalize disease names and locations
    # Step 2c: grounding check — flag values not present in source text
    source_text = article.title + " " + article.content[:3000]
    normalized_events: list[NormalizedEpiEvent] = []
    for event in events:
        disease_id, _ = normalize_disease(event.disease)
        country_code, _ = normalize_location(event.location)
        disease_grounded = is_grounded(event.disease, source_text)
        location_grounded = is_grounded(event.location, source_text)
        if not disease_grounded:
            logger.warning("  Ungrounded disease: %r (not found in source text)", event.disease)
        if not location_grounded:
            logger.warning("  Ungrounded location: %r (not found in source text)", event.location)
        normalized_events.append(
            NormalizedEpiEvent(
                **event.model_dump(),
                disease_id=disease_id,
                country_code=country_code,
                disease_grounded=disease_grounded,
                location_grounded=location_grounded,
            )
        )
    events = normalized_events

    # Step 3: novelty scoring — FSD duplicate check first
    is_dup, sim, nearest_url = fsd.search(source_text, config.fsd_threshold)
    if is_dup:
        novelty = NoveltyResult(
            score=0.05,
            reason=(
                f"Near-duplicate article (cosine={sim:.2f} ≥ {config.fsd_threshold})"
                f" of: {nearest_url}"
            ),
        )
        logger.info("  DUPLICATE (cosine=%.2f) — KB lookup skipped", sim)
    else:
        novelty = article_novelty_score(events)

    score_fin = final_score(score_interest=rel.score, score_novelty=novelty.score)

    logger.info(
        "  interest=%.2f  novelty=%.2f  final=%.2f  events=%d",
        rel.score,
        novelty.score,
        score_fin,
        len(events),
    )

    # Step 4: persist
    with get_connection() as conn:
        article_id = _save_article(conn, article, rel.score, novelty.score, score_fin)
        if article_id and events:
            _save_events(conn, article_id, events)

    if events and not is_dup:
        update_kb(events)

    # Add article to FSD index (after scoring, so re-runs detect this article as duplicate)
    fsd.add(source_text, article.url)

    results.append(
        {
            "title": article.title,
            "url": article.url,
            "date": article.scraped_at.strftime("%Y-%m-%d"),
            "score_interest": round(rel.score, 3),
            "score_novelty": round(novelty.score, 3),
            "score_final": round(score_fin, 3),
            "interest_justification": rel.justification,
            "novelty_reason": novelty.reason,
            "events": [e.model_dump() for e in events],
        }
    )


def run(n: int = 20, output: str = "data/results.json") -> None:
    """Run the full EBS pipeline.

    Args:
        n: Number of recent WHO DON articles to fetch.
        output: Path to write the ranked JSON results.
    """
    init_db()
    init_queue()
    Path(output).parent.mkdir(parents=True, exist_ok=True)

    fsd = get_fsd_index()

    logger.info("=== EBS-LLM pipeline starting ===")
    logger.info("Fetching %d recent WHO DON articles...", n)
    articles = fetch_recent(n=n)
    logger.info("Fetched %d articles — enqueuing.", len(articles))

    for article in articles:
        enqueue("relevance", article.model_dump(mode="json"))

    results = []
    processed = 0
    errors = 0

    while True:
        item = dequeue("relevance")
        if item is None:
            break
        queue_id, payload = item
        article = Article(**payload)
        try:
            _process_article(article, fsd, results)
            mark_done(queue_id)
            processed += 1
        except Exception as exc:
            logger.error("  ERROR processing %s: %s", article.url, exc)
            mark_error(queue_id)
            errors += 1

    # Sort by final score descending
    results.sort(key=lambda r: r["score_final"], reverse=True)

    with open(output, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    logger.info(
        "=== Done: %d processed (%d errors), results at %s ===",
        processed,
        errors,
        output,
    )
    return results


def main() -> None:
    """CLI entry point for ``ebs-run``."""
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    run(n=n)


if __name__ == "__main__":
    main()
