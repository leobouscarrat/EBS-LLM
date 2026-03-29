"""Tests for the grounding check module."""

import pytest

from ebs_llm.extractor.grounding import is_grounded


# ── Exact substring matches ───────────────────────────────────────────────────

def test_exact_match():
    assert is_grounded("Nipah virus", "Confirmed cases of Nipah virus in Bangladesh.") is True

def test_exact_match_case_insensitive():
    assert is_grounded("nipah virus", "Confirmed cases of Nipah Virus in Bangladesh.") is True

def test_exact_match_with_punctuation():
    assert is_grounded("Democratic Republic of the Congo", "Ebola in the Democratic Republic of the Congo.") is True

# ── Fuzzy / paraphrased matches ───────────────────────────────────────────────

def test_fuzzy_minor_spelling():
    # "Nipah" with one char difference
    assert is_grounded("Nipah virus", "Confirmed Nipah-virus cases reported.") is True

def test_fuzzy_canonical_vs_common_name():
    # "mpox" and "monkeypox" are synonyms but too different for difflib (ratio ~0.62 < 0.80).
    # Grounding checks text spans, not synonymy — synonym resolution is the normalizer's job.
    # If the LLM outputs "mpox" but the text says "monkeypox", grounding returns False (expected).
    assert is_grounded("mpox", "An outbreak of monkeypox has been confirmed.") is False

def test_fuzzy_country_abbreviation():
    # LLM inferred country name close to what's in text
    assert is_grounded("Bangladesh", "The event occurred in Bangladesh, confirmed by WHO.") is True

# ── Hallucinated values — should return False ─────────────────────────────────

def test_hallucinated_disease():
    assert is_grounded("Ebola virus disease", "Cases of Nipah virus confirmed in Bangladesh.") is False

def test_hallucinated_country():
    assert is_grounded("France", "An outbreak was reported in Bangladesh and India.") is False

def test_hallucinated_completely_absent():
    assert is_grounded("yellow fever", "Cholera cases rising in South Sudan.") is False

# ── Edge cases ────────────────────────────────────────────────────────────────

def test_empty_candidate():
    assert is_grounded("", "Some article text.") is False

def test_whitespace_candidate():
    assert is_grounded("   ", "Some article text.") is False

def test_candidate_longer_than_text():
    assert is_grounded("a very long disease name that is not present", "short text") is False

def test_all_punctuation_candidate():
    # All-punctuation candidates normalize to "" — should not match anything
    assert is_grounded("---", "Some article text.") is False

def test_title_contributes_to_grounding():
    # Grounding checks title + content — disease in title should be found
    source = "Marburg virus disease - Ethiopia\nThis article describes the outbreak response."
    assert is_grounded("Marburg virus disease", source) is True

def test_location_inferred_from_city_not_grounded():
    # LLM inferred "India" from "West Bengal" — "India" not in source text
    assert is_grounded("India", "Cases confirmed in West Bengal.") is False

def test_location_inferred_from_city_grounded():
    # If the country itself is mentioned, it should be grounded
    assert is_grounded("India", "Cases confirmed in West Bengal, India.") is True
