# EBS-LLM — Domain invariants

Loaded when Claude accesses files in this directory. Complements the root CLAUDE.md.

## Core models (`schemas.py`)

```python
EpiStatus = Literal["endemic", "epidemic_rising", "epidemic_falling", "sporadic", "unknown"]
Population = Literal["human", "animal", "vegetal", "unknown"]
```

`EpiEvent` MVP fields (all required): `disease`, `location`, `date_start`, `population`, `epi_status`
`RelevanceResult` must include: `score: float [0,1]`, `relevant: bool`, `justification: str`

Never add fields not in SPEC.md §2.2 without updating the spec first.

## Score formula (SPEC §2.4)

```
score_final = α × score_novelty + (1 - α) × score_interest
```

Early-exit rule: if `score_interest < interest_threshold` → skip novelty, drop article.
All weights are provisional — do not hardcode numeric scores outside `config.py`.

## Novelty rules (SPEC §5.3)

| Condition | Score |
|---|---|
| `(disease, location)` not in KB | 1.0 |
| Last seen > `kb_expiry_days` ago | 0.9 |
| `epi_status` changed | 0.8 |
| Known, same status | 0.1 |

## Config singleton

All tunable parameters live in `config.py`. Import the singleton:

```python
from ebs_llm.config import config
```

Never hardcode `alpha`, `interest_threshold`, `kb_expiry_days`, model names, or `db_path`.

## LLM model note

`qwen2.5:3b` is the MVP model for both relevance and extraction. Do not switch to
`qwen3.5:9b` via the OpenAI-compat Ollama endpoint — its thinking mode is incompatible.
