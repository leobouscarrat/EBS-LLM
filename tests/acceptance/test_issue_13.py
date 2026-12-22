"""Acceptance tests for issue #13 — geo normalisation V2 (PR #23).

One test per acceptance criterion of issue #13:
https://github.com/leobouscarrat/EBS-LLM/issues/13

All tests are offline (country-converter and geonamescache ship their data).
"""

import importlib.metadata

from ebs_llm.extractor.normalizer.geo import normalize_location


def _code(location):
    code, normalized = normalize_location(location)
    assert normalized is True, f"{location!r} was not normalised"
    return code


# ── Criterion 1: country-converter and geonamescache are declared dependencies ──


def test_ac_dependencies_declared_in_pyproject():
    deps = importlib.metadata.requires("ebs-llm") or []
    assert any(d.lower().startswith("country-converter") for d in deps), (
        "country-converter missing from installed dependencies"
    )
    assert any(d.lower().startswith("geonamescache") for d in deps), (
        "geonamescache missing from installed dependencies"
    )


# ── Criterion 2: every known V1 bug from the issue is fixed ──


_V1_BUG_CASES = [
    ("Republic of Korea", "KR"),
    ("Iran (Islamic Republic of)", "IR"),
    ("Allemagne", "DE"),
    ("États-Unis", "US"),
    ("Wuhan", "CN"),
    ("Riyadh", "SA"),
    ("North Kivu", "CD"),
]


def test_ac_all_v1_bugs_fixed():
    for raw, expected in _V1_BUG_CASES:
        assert _code(raw) == expected, f"{raw!r}: expected {expected}, got {_code(raw)}"


# ── Criterion 3: common French and Spanish names resolve ──


def test_ac_french_and_spanish_names_resolve():
    assert _code("Allemagne") == "DE"
    assert _code("États-Unis") == "US"
    assert _code("España") == "ES"


# ── Criterion 4: major WHO DON cities resolve to their country ──


_WHO_CITIES = [
    ("Wuhan", "CN"),
    ("Riyadh", "SA"),
    ("Karachi", "PK"),
    ("Kinshasa", "CD"),
    ("Lagos", "NG"),
    ("Nairobi", "KE"),
    ("Dakar", "SN"),
]


def test_ac_major_who_cities_resolve_to_country():
    for city, expected in _WHO_CITIES:
        assert _code(city) == expected, f"{city!r}: expected {expected}, got {_code(city)}"


# ── Criterion 5: override table for frequent regions ──


def test_ac_region_overrides():
    assert _code("North Kivu") == "CD"
    assert _code("South Kivu") == "CD"
    assert _code("Ituri") == "CD"
    assert _code("Équateur") == "CD" or _code("Equateur province") == "CD"
    assert _code("Hejaz") == "SA"


# ── Criteria 6 & 7: full test suite and lint are covered by CI on this branch;
#    they are verified in the ship-review run itself (uv run pytest / ruff),
#    not duplicated here.
