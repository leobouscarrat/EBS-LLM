# Architecture overview

## Pipeline

```
[WHO DON] → [Relevance Filter] → [Event Extractor] → [Normalizer] → [Novelty Scorer] → results.json
              LLM score 0–1        LLM structured        disease+geo    KB lookup
```

Each stage is independently importable and testable. See `SPEC.md` for authoritative requirements.

## Components

| Component | Path | Responsibility |
|---|---|---|
| Config | `src/ebs_llm/config.py` | Singleton configuration |
| Models | `src/ebs_llm/models.py` | EpiEvent Pydantic model |
| Pipeline | `src/ebs_llm/pipeline.py` | Orchestration |

*Update this table when a new component is added.*

## ADRs

See [decisions/](../decisions/index.md) for all architecture decision records.
