# EBS-LLM

## What

Automated epidemiological event-based surveillance pipeline using open-source LLMs.

```
[WHO DON] → [Relevance Filter] → [Event Extractor] → [Normalizer] → [Novelty Scorer] → results.json
              LLM score 0–1        LLM structured        disease+geo    KB lookup
```

Stack: Python 3.11 · uv · Ollama (`qwen2.5:3b`) · instructor + Pydantic · SQLite · pytest

Key files: `src/ebs_llm/config.py` (singleton config) · `src/ebs_llm/schemas.py` (EpiEvent) · `SPEC.md` (authoritative spec)

## Why

Small expert teams are overwhelmed by daily article volume. The pipeline ranks articles by
`score_final = 0.65 × novelty + 0.35 × interest` so analysts focus on what actually matters.
All score values are provisional — see `SPEC.md §10` for calibration checklist.

## How

**Run commands**
```bash
uv run ebs-run          # run pipeline (20 most recent WHO DON articles)
uv run pytest           # run tests (fully mocked, no network/Ollama required)
uv run ruff check src/  # lint
uv run ruff format src/ # format
```

**Git workflow** — always work on a dedicated branch, never directly on `master`:
```bash
git checkout master && git pull
git checkout -b <prefix>/<short-description>
```

Branch prefixes: `feat/` · `fix/` · `eval/` · `chore/`

Before committing: verify master is the base and you are on a feature branch.

## Agents

Three custom subagents are available in `.claude/agents/`:
- `researcher` — deep web research (opus + WebSearch), use for literature and dataset questions
- `spec-reviewer` — checks code conformity against SPEC.md, cite file:line for every deviation
- `eval-runner` — runs `eval/ebs_eval.py` and maps results to SPEC.md §10 calibration checklist
