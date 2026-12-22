# Architecture overview

## Pipeline

```
[WHO DON]   ┐
            ├→ queue:'scraped' → RelevanceWorker → 'filtered' → ExtractorWorker → 'extracted'
[PADI-web]  ┘   → NormalizerWorker → 'scored' → ScorerWorker → SQLite (articles, events, kb_edges)
```

Sources are registered in `src/ebs_llm/scraper/__init__.py` (`SOURCES`) and selected with
`uv run ebs-run --source who_don|padiweb|all` (default `all`). Each scraper returns
`list[Article]`; the pipeline deduplicates by URL (against the `articles` table and within the
run) before enqueueing. With `--source all`, a failing source is logged and skipped rather than
aborting the run.

Each stage is a `BaseWorker` subclass that drains one stage of the SQLite queue; stages never
import or call each other. Only `pipeline.py` orchestrates. `results.json` is an opt-in export
(`uv run ebs-run --export`) — the database is the source of truth.

See `SPEC.md` for authoritative requirements and
[ADR-002](../decisions/ADR-002-queue-architecture.md) for the queue/worker decision record.
Field notes on the PADI-web API (pagination and text-field quirks) are in
[padiweb-api.md](padiweb-api.md).

## Components

| Component | Path | Responsibility |
|---|---|---|
| Config | `src/ebs_llm/config.py` | Singleton configuration |
| Schemas | `src/ebs_llm/schemas.py` | Pydantic models (`Article`, `EpiEvent`, …) |
| DB | `src/ebs_llm/db.py` | SQLite schema for articles / events / KB |
| Queue | `src/ebs_llm/queue.py` | Multi-stage queue: atomic dequeue, stuck-item rescue |
| Workers | `src/ebs_llm/workers/` | One `BaseWorker` per stage (relevance, extractor, normalizer, scorer) |
| Scrapers | `src/ebs_llm/scraper/` | `SOURCES` registry + `who_don.py`, `padiweb.py` |
| Pipeline | `src/ebs_llm/pipeline.py` | Orchestration, source selection, URL dedup, `--export` |

## Queue stages

| Stage | Worker | Produces |
|---|---|---|
| `scraped` | `RelevanceWorker` | `filtered` (or drops the article) |
| `filtered` | `ExtractorWorker` | `extracted` (events + FSD verdict) |
| `extracted` | `NormalizerWorker` | `scored` (normalized events) |
| `scored` | `ScorerWorker` | terminal — persists, updates KB and FSD |

*Update this table when a new component is added.*

## ADRs

See [decisions/](../decisions/index.md) for all architecture decision records.
