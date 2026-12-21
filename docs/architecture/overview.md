# Architecture overview

## Pipeline

```
[WHO DON] → queue:'scraped' → RelevanceWorker → 'filtered' → ExtractorWorker → 'extracted'
          → NormalizerWorker → 'scored' → ScorerWorker → SQLite (articles, events, kb_edges)
```

Each stage is a `BaseWorker` subclass that drains one stage of the SQLite queue; stages never
import or call each other. Only `pipeline.py` orchestrates. `results.json` is an opt-in export
(`uv run ebs-run --export`) — the database is the source of truth.

See `SPEC.md` for authoritative requirements and
[ADR-002](../decisions/ADR-002-queue-architecture.md) for the queue/worker decision record.

## Components

| Component | Path | Responsibility |
|---|---|---|
| Config | `src/ebs_llm/config.py` | Singleton configuration |
| Schemas | `src/ebs_llm/schemas.py` | Pydantic models (`Article`, `EpiEvent`, …) |
| DB | `src/ebs_llm/db.py` | SQLite schema for articles / events / KB |
| Queue | `src/ebs_llm/queue.py` | Multi-stage queue: atomic dequeue, stuck-item rescue |
| Workers | `src/ebs_llm/workers/` | One `BaseWorker` per stage (relevance, extractor, normalizer, scorer) |
| Pipeline | `src/ebs_llm/pipeline.py` | Orchestration + `--export` |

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
