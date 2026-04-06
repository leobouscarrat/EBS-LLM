"""End-to-end pipeline: scrape -> filter -> extract -> normalize -> score -> store.

Entry point: ``ebs-run`` (see pyproject.toml).
Orchestrates four independent workers in sequence (ADR-002).
"""

import argparse
import json
import logging
from pathlib import Path

from .db import get_connection, init_db
from .queue import enqueue, init_queue
from .scraper.who_don import fetch_recent
from .workers import ExtractorWorker, NormalizerWorker, RelevanceWorker, ScorerWorker

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def _write_results_json(output_path: str) -> None:
    """Query the articles table and write ranked results to a JSON file.

    Args:
        output_path: Path to the output JSON file.
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    with get_connection() as conn:
        rows = conn.execute(
            """SELECT a.url, a.source, a.title, a.lang, a.scraped_at,
                      a.score_interest, a.score_novelty, a.score_final, a.processed_at
               FROM articles a
               ORDER BY a.score_final DESC"""
        ).fetchall()

    results = []
    for row in rows:
        results.append(
            {
                "title": row["title"],
                "url": row["url"],
                "source": row["source"],
                "date": row["scraped_at"][:10] if row["scraped_at"] else None,
                "score_interest": row["score_interest"],
                "score_novelty": row["score_novelty"],
                "score_final": row["score_final"],
            }
        )

    with open(output_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    logger.info("Exported %d articles to %s", len(results), output_path)


def run(n: int = 20, export: bool = False) -> None:
    """Run the full EBS pipeline.

    Enqueues articles into the ``'scraped'`` stage, then runs four workers
    in sequence: Relevance -> Extractor -> Normalizer -> Scorer.

    Args:
        n: Number of recent WHO DON articles to fetch.
        export: If True, write results to ``data/results.json`` after processing.
    """
    init_db()
    init_queue()

    logger.info("=== EBS-LLM pipeline starting ===")
    logger.info("Fetching %d recent WHO DON articles...", n)
    articles = fetch_recent(n=n)
    logger.info("Fetched %d articles -- enqueuing.", len(articles))

    for article in articles:
        enqueue("scraped", article.model_dump(mode="json"))

    relevance_count = RelevanceWorker().run_all()
    extractor_count = ExtractorWorker().run_all()
    normalizer_count = NormalizerWorker().run_all()
    scorer_count = ScorerWorker().run_all()

    logger.info(
        "=== Done: relevance=%d extractor=%d normalizer=%d scorer=%d ===",
        relevance_count,
        extractor_count,
        normalizer_count,
        scorer_count,
    )

    if export:
        _write_results_json("data/results.json")


def main() -> None:
    """CLI entry point for ``ebs-run``."""
    parser = argparse.ArgumentParser(description="EBS-LLM pipeline")
    parser.add_argument("n", nargs="?", type=int, default=20, help="Number of articles to fetch")
    parser.add_argument("--export", action="store_true", help="Write data/results.json after run")
    args = parser.parse_args()
    run(n=args.n, export=args.export)


if __name__ == "__main__":
    main()
