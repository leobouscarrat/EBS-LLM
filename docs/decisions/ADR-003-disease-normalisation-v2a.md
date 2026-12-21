---
adr: "003"
title: Multilingual disease normalisation via Wikidata P699
status: Accepted
date: 2026-12-21
deciders: []
tags: [normalisation, diseases, multilingual, wikidata, ontology]
---

# ADR-003: Multilingual disease normalisation via Wikidata P699

## Status
Accepted

## Context and Problem Statement

V1 resolved disease names against `doid.obo` only: English names and synonyms, plus
a hand-maintained override dict. `SPEC.md §5.2.2` lists the resulting failures —
French, Spanish and Arabic names resolve to nothing, and the substring fallback
returns wrong IDs because it takes the first match in dict order.

Issue #14 specified the fix as "load the Hugging Face datasets from Bouscarrat et al.
(LREC 2020)": `euranova/orphanet_translation` and `euranova/wikidata_property_extraction`.

**Neither exists as a Hugging Face dataset.** Both are GitHub code repositories —
SPARQL extractors with no bundled data (`huggingface.co/api/datasets/<name>` → 401/404;
`datasets-server is-valid` → "does not exist"). The issue's own dependency criterion
("add `datasets` if needed") therefore had no subject. Its three acceptance-criteria
DOIDs were also wrong (`nipah`→0050175 is *tick-borne encephalitis*, `plague`→0050157
is *cryptogenic organizing pneumonia*, `anthrax`→0050039 is *oropharyngeal anthrax*),
and the two "bugs" it reported (`nipah`→0050192, `plague`→3482) are in fact the
correct IDs.

So the decision was not "which dataset" but "which multilingual source gives us
label → DOID at all".

## Decision Drivers

* French, Spanish and Arabic disease names must resolve without a translation step
* No paid API, no API key, no large runtime dependency
* Must not regress the English WHO DON names V1 already resolves
* Must degrade gracefully offline — the pipeline runs on a single VPS
* Overrides must be able to outrank a wrong machine match
* Refreshable, since ontologies drift

## Considered Options

* **Option A**: Bundle a static multilingual lookup table in the repo
* **Option B**: Wikidata property **P699 (Disease Ontology ID)** labels, fetched at build/refresh time and cached (chosen)
* **Option C**: Orphadata XML exports (`orphadata.com`, 73 MB per language) joined to DOID via ORPHA→DOID cross-references

## Decision Outcome

Chosen option: **Option B**.

Wikidata links an entity to its DOID through P699, and that same entity carries
labels in every language. One query per language yields the whole
`{label, lang} → DOID` map, with no intermediate ontology join — exactly what
Orphanet would have required via `ExternalReferenceList`.

Queries go to the **QLever** mirror (`qlever.dev/api/wikidata`) rather than
`query.wikidata.org`: the public endpoint rate-limits (HTTP 429/502) and its
per-request limits make a bulk export slow, while QLever answers a full
per-language export in 35–317 ms.

Verified coverage: **23,460 entries** — en 10,827 / fr 6,392 / es 3,226 / ar 3,015.

### Resolution order

1. Manual overrides (English + fr/es/ar WHO DON terms)
2. Multilingual index, detected language
3. Multilingual index, any language
4. DOID OBO exact match
5. DOID OBO substring match, **ranked** (equal-length first, then shortest label)

Overrides are first because their whole purpose is to beat a wrong machine result.

### Ranked substring matching

The V1 fallback was a bare scan over a dict, so the winner depended on insertion
order. Measured against `doid.obo`: `"nipah"` → *Nipah virus encephalitis* could
lose to an unrelated label, `"plague"` → *pneumonic plague* (DOID:10398) instead
of *plague* (DOID:3482). Ranking by `(not same length, label length)` makes the
closest label win deterministically.

### Caching

The index is written to `data/disease_multilingual.json` (gitignored, like
`doid.obo`). `load_multilingual_index(refresh=True)` re-fetches;
`scripts/check_doid_overrides.py --refresh` is the operator entry point. A corrupt
cache is logged and ignored rather than fatal.

### Consequences

* Good, because fr/es/ar names resolve directly, with no translation hop
* Good, because coverage is ~23k labels versus ~32k English-only OBO entries, at 1.1 MB cached
* Good, because a dead endpoint degrades to OBO + overrides instead of raising
* Good, because the ranked substring fix removes an order-dependent class of bug
* Neutral, because Wikidata lags DOID for some entities — measles (DOID:8622) has no Wikidata item, so it is carried as an override
* Bad, because overrides now cover two things — English corrections *and* multilingual terms for entities Wikidata lacks; the two use cases are merged in one dict
* Bad, because `detect_language` is heuristic (Arabic script, diacritics, a small vocab list); a misdetection falls through to the language-agnostic pass rather than failing
* Bad, because no automated CI check asserts Wikidata's coverage over time; `check_doid_overrides.py` must be run manually

### Confirmation

`uv run pytest` passes offline (every multilingual source mocked). `uv run python
scripts/check_doid_overrides.py` reports all overrides resolving, all DOIDs
existing in `doid.obo`, and all WHO DON sample terms correct. `uv run ruff check
src/` is clean.

## Pros and Cons of the Options

### Option A — static bundled table

* Good, because fully offline and deterministic
* Bad, because it is a frozen ontology, with no refresh path
* Bad, because it would be a hand-curated artefact we cannot audit against a source

### Option B — Wikidata P699 via QLever (chosen)

* Good, because the label→DOID link is authoritative and multilingual by construction
* Good, because refresh is one HTTP call per language
* Neutral, because it depends on a third-party mirror staying up — mitigated by the disk cache

### Option C — Orphadata XML

* Good, because expert-validated translations where they exist
* Bad, because 73 MB per language and a DOID join through `ExternalReferenceList`
* Bad, because coverage is rare diseases — measles and Ebola are not Orphanet entities
* Bad, because the parse is far heavier than the problem needs

## More Information

* `SPEC.md §5.2.2` — disease normalisation
* `src/ebs_llm/extractor/normalizer/disease.py` — implementation
* `scripts/check_doid_overrides.py` — coverage diagnostic
* Issue #14 — original request, including the incorrect DOIDs noted above
