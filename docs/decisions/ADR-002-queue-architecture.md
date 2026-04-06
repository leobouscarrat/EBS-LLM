---
adr: "002"
title: Multi-stage queue with independent stage workers
status: Accepted
date: 2026-04-06
deciders: []
tags: [queue, architecture, pipeline, workers]
---

# ADR-002: Multi-stage queue with independent stage workers

## Status
Accepted

## Context and Problem Statement

The V1 pipeline (`pipeline.py`) enqueues all articles into a single `'relevance'` stage, then processes every subsequent step (LLM extraction, normalization, FSD deduplication, KB scoring, DB persistence) inline inside a single `_process_article()` function. The queue is a façade: the `'extractor'` and `'novelty'` stages defined in the schema are never used. This violates the multi-stage architecture described in SPEC §3.1, creates a 90-line god function with 8 responsibilities, and makes stages impossible to run independently, retry selectively, or parallelize.

The V1 dequeue implementation also has a latent atomicity bug: it does a SELECT then a separate UPDATE, which would let two concurrent workers pick the same item. Items that crash mid-processing stay permanently in `'processing'` state with no rescue path.

As the pipeline grows to multiple sources (ProMED, MedISys — see SPEC §4.1), each with different polling frequencies, independent stage workers become a hard requirement.

## Decision Drivers

* Each pipeline stage must be independently invokable, testable, and retryable
* Dequeue must be atomic — safe for future concurrent workers
* Stuck items (crash during processing) must be automatically rescued
* Deployment remains single-VPS, solo-researcher — no external broker
* Workers must be parallelism-ready without structural changes
* SPEC §3.2: documents must exist in the Document Store before being processed by downstream stages

## Considered Options

* **Option A**: Keep the current monolithic `_process_article()` and nominal queue (status quo)
* **Option B**: True multi-stage SQLite queue with independent `BaseWorker` subclasses (chosen)
* **Option C**: Replace SQLite queue with Redis + Celery workers

## Decision Outcome

Chosen option: **Option B**, because it aligns with the SPEC §3.1 architecture, fixes the atomicity and stuck-item problems, and keeps the deployment requirements identical to ADR-001 (SQLite, no external services).

### Queue stage contract

Four named stages replace the current single stage:

```
'scraped'   → RelevanceWorker  → 'filtered'
'filtered'  → ExtractorWorker  → 'extracted'   (FSD dedup check happens here)
'extracted' → NormalizerWorker → 'scored'
'scored'    → ScorerWorker     → done           (KB update + DB persist + FSD update)
```

Each stage's payload is a self-contained JSON blob. A worker only knows its `input_stage` and `output_stage` — it does not call into other workers.

### Atomic dequeue

The SELECT + UPDATE race is replaced by a single SQL statement that locks with a `locked_until` timestamp:

```sql
UPDATE queue
SET locked_until = <now + lock_window>
WHERE id = (
    SELECT id FROM queue
    WHERE stage = ? AND status = 'pending'
      AND (locked_until IS NULL OR locked_until < <now>)
    ORDER BY id LIMIT 1
)
RETURNING id, payload
```

SQLite WAL mode (already enabled) makes this safe without an external lock manager.

### Stuck-item rescue

Each worker calls `rescue_stale(stage, timeout_minutes)` at the start of `run_all()`. This resets `locked_until = NULL` for any item locked longer than the configured timeout, making it available for the next worker run. Items that fail permanently are marked `status='error'` with the exception message stored.

### `BaseWorker` abstraction

```python
class BaseWorker:
    input_stage: str
    output_stage: str | None  # None = terminal stage

    def process(self, payload: dict) -> dict | None: ...
    def run_one(self) -> bool: ...   # dequeue → process → enqueue result
    def run_all(self) -> int: ...    # drain stage; returns count processed
```

Concrete workers: `RelevanceWorker`, `ExtractorWorker`, `NormalizerWorker`, `ScorerWorker` in `src/ebs_llm/workers/`.

### Orchestration (single process, MVP)

`pipeline.py` calls each worker's `run_all()` in sequence:

```python
RelevanceWorker().run_all()
ExtractorWorker().run_all()
NormalizerWorker().run_all()
ScorerWorker().run_all()
```

For future parallel execution, each worker's `run_all()` can be moved to a thread or subprocess without structural changes — the queue provides the coordination boundary.

### FSD save batching

`FSDIndex.add()` no longer calls `_save()` on every article. `ScorerWorker.run_all()` calls `fsd.save()` once at the end of the batch.

### DB-first output

The web UI queries SQLite directly. `results.json` is no longer written by default; it is an opt-in export via `uv run ebs-run --export`. This preserves run history and removes the overwrite-on-rerun problem.

### Consequences

* Good, because each stage is independently testable with a simple payload dict
* Good, because dequeue is atomic — safe for future concurrent workers
* Good, because stuck items are automatically rescued on next run
* Good, because adding a new source (ProMED) requires only a new scraper that enqueues into `'scraped'` — no changes to downstream stages
* Good, because FSD writes are batched, not per-article
* Neutral, because single-process sequential execution has identical throughput to V1 for the current WHO DON volume
* Bad, because the payload contract between stages must be kept in sync — payload schema changes require updating the producing and consuming worker together

### Confirmation

`uv run pytest` must pass with all four worker classes independently unit-tested using payload dicts (no Ollama, no DB on disk). `uv run ebs-run` must complete end-to-end with all four stages populated in the queue table.

## Pros and Cons of the Options

### Option A — Keep monolithic `_process_article()` (status quo)

* Good, because no migration effort
* Bad, because stages cannot be retried, skipped, or run independently
* Bad, because the SELECT+UPDATE race condition is a latent bug for any future parallelism
* Bad, because stuck items require manual DB intervention to recover

### Option B — Multi-stage SQLite queue with `BaseWorker` (chosen)

* Good, because matches SPEC §3.1 architecture exactly
* Good, because atomic dequeue and stuck-item rescue are built in
* Good, because `BaseWorker` interface is parallelism-ready without structural change
* Neutral, because SQLite concurrent write throughput is the ceiling — acceptable for current volume

### Option C — Redis + Celery

* Good, because proven at scale, built-in retry and scheduling
* Bad, because adds an external broker service, contradicting the offline-first constraint of ADR-001
* Bad, because significant ops overhead for a solo-researcher deployment
* Bad, because overkill for the current article volume (20–200/day)

## More Information

* `SPEC.md §3.1` — authoritative pipeline architecture diagram
* `SPEC.md §3.2` — queue and containerisation decision points
* `ADR-001` — core stack selection (SQLite + Python + Ollama)
* `src/ebs_llm/workers/` — implementation of this decision
