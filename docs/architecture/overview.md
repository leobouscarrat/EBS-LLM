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
| Normalizers | `src/ebs_llm/extractor/normalizer/` | `disease.py` (DOID / Wikidata P699 multilingual), `geo.py` (pycountry) |
| Pipeline | `src/ebs_llm/pipeline.py` | Orchestration + `--export` |

## Disease normalisation

`normalize_disease(name)` resolves a name in English, French, Spanish or Arabic to a DOID.
Resolution order: manual overrides → multilingual index (Wikidata P699) → DOID OBO exact →
DOID OBO substring (ranked). Sources are cached under `data/` and any unavailable source
degrades to empty rather than raising. See [ADR-003](../decisions/ADR-003-disease-normalisation-v2a.md).

Coverage is verified with `uv run python scripts/check_doid_overrides.py [--refresh]`.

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
