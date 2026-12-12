"""End-to-end pipeline: scrape → filter → extract → normalize → score → store.

Orchestration only (ADR-002). Each stage is a ``BaseWorker`` draining its own
stage of the SQLite queue; this module dequeues nothing itself.

Entry point: ``ebs-run`` (see pyproject.toml). Pass ``--export`` to also write
``results.json`` — the database is the source of truth (ADR-002).
"""

import json
import logging
import sys
from pathlib import Path

from .db import get_connection, init_db
from .queue import enqueue, init_queue
from .scraper.who_don import fetch_recent
from .workers import ExtractorWorker, NormalizerWorker, RelevanceWorker, ScorerWorker

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

DEFAULT_OUTPUT = "data/results.json"


def _write_results_json(output: str = DEFAULT_OUTPUT, db_path: str | None = None) -> None:
    """Export every stored article (with its events) to a ranked JSON file.

    Args:
        output: Destination path. Parent directories are created.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Writes ``[]`` when no articles are stored — it never raises on an empty DB.
    """
    with get_connection(db_path) as conn:
        articles = [dict(row) for row in conn.execute("SELECT * FROM articles")]
        events = [dict(row) for row in conn.execute("SELECT * FROM events ORDER BY id")]

    events_by_article: dict[int, list[dict]] = {}
    for event in events:
        events_by_article.setdefault(event["article_id"], []).append(event)

    results = []
    for article in articles:
        results.append(
            {
                "title": article["title"],
                "url": article["url"],
                "date": (article["scraped_at"] or "")[:10],
                "score_interest": article["score_interest"],
                "score_novelty": article["score_novelty"],
                "score_final": article["score_final"],
                "events": events_by_article.get(article["id"], []),
            }
        )
    results.sort(key=lambda r: r["score_final"] or 0.0, reverse=True)

    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False))
    logger.info("Exported %d article(s) to %s", len(results), path)


def run(
    n: int = 20,
    export: bool = False,
    output: str = DEFAULT_OUTPUT,
    db_path: str | None = None,
) -> None:
    """Run the full EBS pipeline through the four queue stages.

    Args:
        n: Number of recent WHO DON articles to fetch.
        export: Also write ``output`` as ranked JSON (off by default).
        output: Path used when ``export`` is true.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    init_db(db_path)
    init_queue(db_path)

    logger.info("=== EBS-LLM pipeline starting ===")
    logger.info("Fetching %d recent WHO DON articles...", n)
    articles = fetch_recent(n=n)
    logger.info("Fetched %d articles — enqueuing.", len(articles))

    for article in articles:
        enqueue("scraped", article.model_dump(mode="json"), db_path=db_path)

    counts = {
        "relevance": RelevanceWorker(db_path=db_path).run_all(),
        "extractor": ExtractorWorker(db_path=db_path).run_all(),
        "normalizer": NormalizerWorker(db_path=db_path).run_all(),
        "scorer": ScorerWorker(db_path=db_path).run_all(),
    }

    if export:
        _write_results_json(output, db_path=db_path)

    logger.info("=== Done: %s ===", ", ".join(f"{k}={v}" for k, v in counts.items()))


def main(db_path: str | None = None) -> None:
    """CLI entry point for ``ebs-run [N] [--export]``.

    Args:
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
    """
    args = sys.argv[1:]
    n = 20
    for arg in args:
        if arg.isdigit():
            n = int(arg)

    run(n=n, export="--export" in args, db_path=db_path)


if __name__ == "__main__":
    main()
