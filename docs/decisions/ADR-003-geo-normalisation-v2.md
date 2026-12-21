---
adr: "003"
title: Geographic normalisation with country-converter + geonamescache
status: Accepted
date: 2026-12-21
deciders: []
tags: [normalizer, geo, data-sources]
---

# ADR-003: Geographic normalisation with country-converter + geonamescache

## Status

Accepted — implements issue #13 (geo normalisation V2).

## Context and Problem Statement

V1 normalised locations with `pycountry`'s exact lookup plus `search_fuzzy`. A diagnostic over
36 real WHO DON values (`scripts/check_geo_normalizer.py`) scored it **18/36**. The failures were
not cosmetic:

* `pycountry.search_fuzzy("Republic of Korea")` returned **`KP`** — North Korea. A silent
  wrong-country, which corrupts the `(disease_id, country_code)` knowledge-base key.
* Formal UN spellings leaked through: `"Iran (Islamic Republic of)"` → `None`.
* No multilingual support: `"Allemagne"`, `"États-Unis"`, `"España"` → `None`.
* No city resolution beyond the coincidental ones: `"Wuhan"`, `"Riyadh"`, `"Karachi"` → `None`.
* No sub-national regions: `"North Kivu"`, `"Équateur province"`, `"Hejaz"` → `None`.

`SPEC.md §5.2.2` already scoped V2 as country-converter + geonamescache + an override table.

## Decision Drivers

* Resolution must be offline — no geocoding API in the pipeline hot path
* Wrong country codes are worse than unresolved ones (they poison the KB novelty signal)
* WHO DON / ProMED feeds carry English, French and Spanish location names
* Small maintenance surface: the project has one maintainer
* Deterministic output — the same string must always resolve the same way

## Considered Options

* **Option A**: Keep `pycountry`, add an ever-growing override table
* **Option B**: `country-converter` (coco) + `geonamescache` + explicit override table (chosen)
* **Option C**: Online geocoding (Nominatim / Google) with a local cache
* **Option D**: `countrynames` (multilingual name database)

## Decision Outcome

Chosen option: **Option B**.

### Resolution pipeline

```
override tables  →  ISO code  →  coco regexes  →  geonamescache cities  →  country keyword  →  None
```

1. **Override tables** (folded keys): DRC provinces, Horn-of-Africa and Saudi regions, plus
   country aliases neither library resolves (`DRC`, `the Netherlands`, `Burma`) and a
   French/Spanish name table keyed by ISO2 (`Allemagne`, `États-Unis`, `España`).
2. **Bare ISO codes** — `DE`, `DEU` pass straight through.
3. **`country-converter` regexes** — coco ships a hand-tuned English regex per country plus an
   `obsolete` alias column. The regexes are compiled once and matched with `re.search`; this is
   what fixes the `Republic of Korea` → `KP` bug and resolves formal UN spellings.
4. **`geonamescache`** — city → country, restricted to cities with ≥ 100 000 inhabitants.
   The threshold matters: GeoNames holds ~34k cities and short names collide with country names
   (`Guinea`, `Male`, `Lima`).
5. **Country keyword** — last resort, matches the longest distinctive word of a country name
   against the input tokens (`"Korea, Republic of"`, `"Nigeriana"`).

Every stage is accent-folded (`"Côte d'Ivoire"` → `"cote d ivoire"`) and lowercase, so callers
need not preserve diacritics.

### Why not rely on `coco.convert()`

coco's `convert()` matches its name tables **exactly** and its own docs state the regexes target
*English* versions of country names. `convert("Allemagne")` returns `"Allemagne"`. The regex
column is the useful part, so we use it directly rather than through `convert()`; this also stops
coco logging a "not found in regex" line for every miss.

### Consequences

* Good — diagnostic score goes **18/36 → 36/36**, wrong-country count **4 → 0**.
* Good — fully offline; total added data is ~7 MB of package data.
* Good — `normalize_location` keeps its `(code | None, bool)` contract, so `NormalizerWorker`
  and `pipeline.py` are untouched.
* Bad — two dependencies instead of one (`pandas` is already a transitive requirement of
  coco; it is now declared explicitly, as it is imported indirectly through `coco.data`).
* Bad — the override table is a maintenance liability: it is hand-curated and will need
  additions as new WHO DON regions appear.
* Bad — no sub-national granularity. All regions of a country collapse to the country code;
  the granularity question stays open in `SPEC.md §5.2.2`.

### Confirmation

`tests/test_normalizers.py` covers each V1 bug, the multilingual names, the major WHO cities,
the region overrides and the resolution priority. `uv run python scripts/check_geo_normalizer.py`
reports `Total: 36/36 correct`.
