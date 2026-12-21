---
adr: "003"
title: FSD index API and persistence layout
status: Accepted
date: 2026-12-21
deciders: []
tags: [fsd, deduplication, faiss]
---

# ADR-003: FSD index API and persistence layout

## Status
Accepted

## Context and Problem Statement

Issue #15 asks for First Story Detection with FAISS, and specifies an API of
`FSDIndex.query(text) -> float`, `add(text, id)`, `save()` and `load()`, plus persistence to
`data/fsd.index` + `data/fsd_ids.json`. The V1 implementation (`novelty/fsd.py`) instead exposed
`search(text, threshold)`, keyed the index by article URL, and wrote the index to disk on **every**
`add()` — the per-article I/O ADR-002 explicitly removed from the contract.

Two questions had to be settled before wiring FSD into the ADR-002 worker chain:

1. What exactly does `query()` return, and where does the threshold come from?
2. How is a vector mapped back to its article, and when is the index written?

## Decision Drivers

* The issue's acceptance criteria are the contract: `query(text)`, `add(text, id)`, `save()`, `load()`
* τ must live in `config.py`, not be passed at every call site (SPEC §10 calibration)
* `add()` must never touch the disk — one `save()` per batch (ADR-002)
* A crash mid-save must not silently misalign vectors and ids
* Duplicates must not pay for a full KB lookup

## Decision Outcome

### `query()` returns a 3-tuple

`query(text, threshold=None) -> tuple[bool, float, id | None]` — `(is_duplicate, cosine_sim,
nearest_id)`. A bare float cannot express "how close, and to what", which the payload and the
stored `novelty_reason` both need. An empty index returns `(False, 0.0, None)` **without loading
the embedding model**, so a cold start costs nothing.

`threshold` defaults to `config.fsd_threshold` (0.85) and is read at call time, so calibration
(SPEC §10) is a config edit, not a code change.

### Ids are opaque and stored in `<path>.ids.json`

`add(text, article_id)` accepts any JSON-serialisable id, preserved verbatim (the URL in the
pipeline — DB integer ids stay ints). The sidecar is `<path>.ids.json` (i.e.
`data/fsd.index.ids.json`), derived from `config.fsd_index_path` by suffixing the file name, which
reads more clearly than the issue's `data/fsd_ids.json` while keeping the same one-file-per-role
shape.

### Writes are buffered; `save()` is the only disk write

`add()`/`add_vector()` append to a dirty buffer. `save()` is a **no-op when nothing changed**, and
`_flush()` writes ids-then-index with an atomic rename on the sidecar. `ScorerWorker.finalize()`
calls `save()` once after draining the batch.

### Load is all-or-nothing

`load()` requires the index and the id sidecar to agree (`ntotal == len(ids)`) and to parse; any
failure — missing file, corrupt bytes, truncated write — discards both and starts empty with a
warning. A silently half-loaded index would flag every article as novel (or return the wrong
`nearest_id`), which is worse than a cold start.

### Vectors are validated and renormalised

`add_vector()`/`query()` renormalise to unit length and reject wrong dimensions, non-finite values
and zero norms. Inner product on unit vectors is cosine similarity, so normalisation is enforced at
the boundary rather than trusted from every caller.

### Duplicates are extracted, not dropped

`ExtractorWorker` queries FSD **before** the LLM call but keeps the extraction for duplicates; the
verdict travels in the payload and `ScorerWorker` caps novelty at `config.fsd_duplicate_score`
(0.05) and skips `update_kb`. Dropping events in the extractor would make the verdict irreversible:
an analyst who disagrees would have to re-run the article through the LLM.

## Consequences

* Good, because τ and the duplicate score are calibrated from `config.py` alone
* Good, because a batch performs exactly one index write regardless of article count
* Good, because a mismatched index/sidecar pair fails safe (cold start, not silent misalignment)
* Good, because FSD sits inside the extractor stage, so the stage remains independently runnable
* Neutral, because exact duplicate texts are still indexed twice (one vector per article); merging
  them changes the id semantics and is deferred until near-duplicate policy is calibrated
* Bad, because the sidecar must be shipped with the index — the pair is one logical artifact
  (`data/fsd.index` + `data/fsd.index.ids.json`)

## Confirmation

`tests/test_fsd.py` covers the API, threshold handling, buffering, persistence, corrupt-file
fallback and vector validation with mocked embeddings; `tests/test_workers.py` covers the extractor
verdict and the one-save-per-batch rule; `test_fsd_verdict_flows_through_the_worker_chain` runs the
real worker chain against a real index. The suite never loads the embedding model.

## More Information

* Issue #15 — FSD déduplication (FAISS MiniLM-L6-v2)
* ADR-002 — multi-stage queue and FSD save batching
* `SPEC.md` §3.1 (pipeline flow) and §10 (calibration checklist)
