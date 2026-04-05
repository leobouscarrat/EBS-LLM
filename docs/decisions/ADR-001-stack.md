---
adr: "001"
title: Core stack selection
status: Accepted
date: 2025-01-01
deciders: []
tags: [stack, llm, storage]
---

# ADR-001: Core stack selection

## Status
Accepted

## Context and Problem Statement
EBS-LLM is a solo research pipeline for epidemiological event-based surveillance. It must run locally (no cloud dependency), process WHO DON articles with an LLM, and be maintainable by a small team. The stack choice determines local reproducibility, inference cost, and integration complexity.

## Decision Drivers
* Must run offline — no external LLM API dependency for inference
* Minimal infrastructure overhead for a research prototype
* Structured output extraction from LLM responses is central to the design
* Fast iteration cycle for a solo developer

## Considered Options
* **Option A**: Python + Ollama + instructor/Pydantic + SQLite
* **Option B**: Python + OpenAI API + Pydantic + PostgreSQL
* **Option C**: Python + llama.cpp direct + manual JSON parsing + SQLite

## Decision Outcome
Chosen option: **Option A**, because it satisfies all local-first requirements while providing structured output via instructor, and SQLite is sufficient for the research-scale data volume.

### Consequences
* Good, because zero inference cost and full offline operation
* Good, because instructor handles structured LLM output robustly without manual parsing
* Bad, because Ollama model quality is lower than hosted APIs — calibration is required (see `SPEC.md §10`)

### Confirmation
`uv run pytest` passes with fully mocked LLM calls. `uv run ebs-run` completes end-to-end without network access beyond WHO DON fetching.

## Pros and Cons of the Options

### Option A — Python + Ollama + instructor + SQLite
* Good, because fully local and reproducible
* Good, because instructor enforces Pydantic schemas on LLM output
* Bad, because smaller models require careful prompt engineering

### Option B — Python + OpenAI API + PostgreSQL
* Good, because higher model quality out of the box
* Bad, because API cost and external dependency contradict research reproducibility goals

### Option C — Python + llama.cpp + manual JSON parsing
* Good, because maximum control over inference
* Bad, because manual JSON parsing is fragile and slow to iterate

## More Information
* `SPEC.md` — authoritative pipeline specification
* `CLAUDE.md` — project conventions and run commands
