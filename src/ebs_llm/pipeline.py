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
from .schemas import Article
from .scraper import SOURCES, fetch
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


def _known_urls(db_path: str | None = None) -> set[str]:
    """Return every article URL already stored in the database.

    Args:
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    Returns:
        Set of stored URLs — the dedup baseline for a new run.
    """
    with get_connection(db_path) as conn:
        return {row["url"] for row in conn.execute("SELECT url FROM articles")}


def _collect_articles(
    source: str, n: int, known: set[str], skipped: set[str]
) -> list[Article]:
    """Fetch one or all sources, skipping URLs already seen.

    A failure in one source while running ``all`` is logged and that source is
    skipped — a dead vendor must never take down the whole run. When a single
    source was named explicitly, its failure propagates: the run asked for it.

    Args:
        source: ``"all"`` or a key of ``SOURCES``.
        n: Articles requested per source.
        known: URLs already in the database; articles matching these are dropped.
        skipped: URLs already collected in this run; updated in place so the
            second source cannot re-add a URL the first one returned.

    Returns:
        Deduplicated articles from every source that succeeded.
    """
    names = list(SOURCES) if source == "all" else [source]
    collected: list[Article] = []

    for name in names:
        try:
            articles = fetch(name, n=n)
        except Exception as exc:  # noqa: BLE001 — one source must not kill the run
            if source != "all":
                raise
            logger.warning("Source %r failed (%s) — skipping it.", name, exc)
            continue

        kept = 0
        for article in articles:
            if article.url in known or article.url in skipped:
                continue
            skipped.add(article.url)
            collected.append(article)
            kept += 1
        logger.info("Source %r: %d article(s), %d new.", name, len(articles), kept)

    return collected


def run(
    n: int = 20,
    export: bool = False,
    output: str = DEFAULT_OUTPUT,
    db_path: str | None = None,
    source: str = "all",
) -> None:
    """Run the full EBS pipeline through the four queue stages.

    Args:
        n: Number of recent articles to fetch per source.
        export: Also write ``output`` as ranked JSON (off by default).
        output: Path used when ``export`` is true.
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.
        source: ``"all"`` (every registered source) or one source name —
            ``"who_don"`` / ``"padiweb"``.
    """
    init_db(db_path)
    init_queue(db_path)

    logger.info("=== EBS-LLM pipeline starting (source=%s) ===", source)
    articles = _collect_articles(source, n, _known_urls(db_path), set())
    logger.info("Fetched %d new article(s) — enqueuing.", len(articles))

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
    """CLI entry point for ``ebs-run [N] [--export] [--source NAME]``.

    Args:
        db_path: Path to the SQLite file. Defaults to ``config.db_path``.

    ``--source`` accepts ``all`` (default) or one name from
    :data:`ebs_llm.scraper.SOURCES` (``who_don``, ``padiweb``).
    """
    args = sys.argv[1:]
    n = 20
    source = "all"
    for i, arg in enumerate(args):
        if arg.isdigit():
            n = int(arg)
        elif arg == "--source" and i + 1 < len(args):
            source = args[i + 1]
        elif arg.startswith("--source="):
            source = arg.split("=", 1)[1]

    if source != "all" and source not in SOURCES:
        raise SystemExit(f"Unknown --source {source!r}. Choose from: all, {', '.join(SOURCES)}")

    run(n=n, export="--export" in args, db_path=db_path, source=source)


if __name__ == "__main__":
    main()
