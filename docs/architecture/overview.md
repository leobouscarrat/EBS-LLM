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
| FSD | `src/ebs_llm/novelty/fsd.py` | FAISS cosine deduplication against previously seen articles |
| Pipeline | `src/ebs_llm/pipeline.py` | Orchestration + `--export` |

## Duplicate detection (FSD)

`ExtractorWorker` queries the FSD index on `title + body[:3000]` before calling the LLM and
attaches the verdict (`fsd_is_duplicate`, `fsd_sim`, `fsd_nearest_url`) to the payload.
`ScorerWorker` caps the novelty at `config.fsd_duplicate_score` and skips the KB lookup for
duplicates, then buffers the article into the index. The index is flushed once per batch
(`ScorerWorker.finalize` → `FSDIndex.save()`), never per article — see
[ADR-003](../decisions/ADR-003-fsd-api-and-index-persistence.md).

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
