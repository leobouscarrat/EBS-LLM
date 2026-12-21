# EBS-LLM

Automated epidemiological Event-Based Surveillance pipeline using open source LLMs.

Inspired by a previous project done a few years ago. The tool monitors open sources (only WHO Disease Outbreak News for now) and ranks articles by a combined novelty × interest score — so small expert teams can focus on what actually matters.

## How it works

```
[WHO DON] → [Relevance Filter] → [Event Extractor] → [Normalizer] → [Novelty Scorer] → [results.json]
              (LLM score)          (LLM structured)    (disease+geo)   (KB lookup)
```

1. **Scraper** — fetches recent WHO Disease Outbreak News articles via the official JSON API
2. **Relevance filter** — LLM scores each article for epidemiological interest (0–1); articles below `interest_threshold` are dropped
3. **Event extractor** — LLM extracts structured events: `{disease, location, date_start, population, epi_status}`
4. **Normalizer** — maps raw disease names to canonical Orphanet/Wikidata IDs (multilingual, using resources from [Bouscarrat et al. LREC 2020](https://aclanthology.org/2020.lrec-1.362/)); normalises locations to country-level ISO codes via GeoNames
5. **Novelty scorer** — compares events against the Knowledge Base (SQLite graph); scores novelty based on whether the `(disease_id, country_code, epi_status)` combination is new, changed, or re-emerged after 6+ months
6. **Final score** — `0.65 × novelty + 0.35 × interest` — results ranked and written to JSON

## Requirements

- Python 3.11+
- [uv](https://github.com/astral-sh/uv)
- [Ollama](https://ollama.ai) running locally with `qwen2.5:3b` pulled

## Installation

```bash
git clone <repo>
cd ebs-llm
uv sync
ollama pull qwen2.5:3b
```

## Usage

```bash
# Run the pipeline (fetches 20 most recent WHO DON articles)
uv run ebs-run

# Or specify how many articles to fetch
uv run python -m ebs_llm.pipeline 10

# Also export a ranked snapshot to data/results.json (opt-in)
uv run ebs-run --export
```

### Example output

```json
[
  {
    "title": "Nipah virus infection - Bangladesh",
    "url": "https://www.who.int/emergencies/disease-outbreak-news/item/2026-DON594",
    "date": "2026-02-06",
    "score_interest": 0.95,
    "score_novelty": 1.0,
    "score_final": 0.933,
    "events": [
      {
        "disease": "Nipah virus",
        "location": "Bangladesh",
        "date_start": "2026-02-01",
        "population": "human",
        "epi_status": "sporadic"
      }
    ]
  }
]
```

## Configuration

All tunable parameters are in `src/ebs_llm/config.py`:

| Parameter | Default | Description |
|---|---|---|
| `alpha` | `0.65` | Weight of novelty in final score (>0.5 = novelty-first) |
| `interest_threshold` | `0.3` | Min interest score — below this, article is dropped |
| `kb_expiry_days` | `180` | Days after which a KB arc is considered expired (re-emergence) |
| `relevance_model` | `qwen2.5:3b` | Ollama model for relevance scoring |
| `extraction_model` | `qwen2.5:3b` | Ollama model for event extraction |
| `fsd_threshold` | `0.85` | Cosine similarity above which an article is a duplicate (FSD) |
| `fsd_duplicate_score` | `0.05` | Novelty score assigned to a duplicate |
| `fsd_index_path` | `data/fsd.index` | FAISS index path (ids kept in `data/fsd.index.ids.json`) |
| `db_path` | `data/ebs.db` | SQLite database path |

> All score values are provisional — see `SPEC.md §10` for calibration checklist.

## Project structure

```
docs/
├── architecture/       # Architecture overview and constraints
├── decisions/          # Architecture Decision Records (ADRs)
└── literature/         # Literature notes and references
src/ebs_llm/
├── config.py           # centralised configuration
├── models.py           # Pydantic models (Article, EpiEvent, ...)
├── db.py               # SQLite schema + helpers
├── queue.py            # SQLite-backed inter-block queue
├── pipeline.py         # end-to-end orchestration
├── scraper/
│   └── who_don.py      # WHO Disease Outbreak News scraper
├── relevance/
│   └── filter.py       # LLM relevance filter
├── extractor/
│   └── event.py        # LLM event extractor
├── novelty/
│   ├── fsd.py          # First Story Detection: FAISS cosine dedup + persistence
│   └── scorer.py       # novelty scorer + KB update logic
tests/                  # 29 unit tests (all mocked, no network/LLM required)
SPEC.md                 # full project specification
```

## Running tests

```bash
uv run pytest
```

Tests are fully mocked (no network calls, no Ollama required).

## Data sources

| Source | Status | Access |
|---|---|---|
| WHO Disease Outbreak News | ✅ MVP | JSON API (public) |
| ProMED | 🔜 V2 | Academic API access pending |
| MedISys / EMM | 🔜 V2 | RSS/XML public |
| CIDRAP, Outbreak News Today | 🔜 V2 | HTML scraping |

## Knowledge Base

The KB is a SQLite graph of `(disease, location, population)` nodes with `epi_status`, `first_seen`, `last_seen`, and `article_count` edges. Novelty rules:

| Condition | Score |
|---|---|
| `(disease, location)` not in KB | 1.0 |
| Last seen > 6 months ago | 0.9 |
| `epi_status` changed | 0.8 |
| Known, same status | 0.1 |
| Near-duplicate article (FSD cosine ≥ `fsd_threshold`) | `fsd_duplicate_score` (0.05) — KB lookup skipped |

Deduplication runs *before* extraction in `ExtractorWorker`: the article text is compared
(cosine similarity, `all-MiniLM-L6-v2` embeddings) against every previously processed article
in a persisted FAISS `IndexFlatIP`. A duplicate still gets extracted and stored — it just cannot
score as novel, so an analyst who disagrees with the verdict has the events available.

## Roadmap

### v0.3 — Architecture multi-stages, normalisation robuste & sources
- [ ] #12 feat: multi-stage workers (ADR-002)
- [ ] #13 fix: geo normalisation V2 (country-converter + geonamescache)
- [ ] #14 feat: disease normalisation V2a (Wikidata/Orphanet multilingue)
- [x] #15 feat: FSD déduplication (FAISS MiniLM-L6-v2)
- [ ] #16 feat: scraper MedISys/EMM (RSS/XML)

- [ ] ProMED scraper (academic API access pending) → v0.4+
- [ ] Additional sources (CIDRAP, Outbreak News Today) → v0.4+
- [ ] LLM fine-tuning on PADI-web / EventEpi datasets
- [ ] Docker Compose deployment
- [ ] Web UI improvements (filters, annotations, expert review)

## License

[MIT](LICENSE)
