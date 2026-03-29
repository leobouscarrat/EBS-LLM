"""Tests for disease and geographic normalizers.

All tests are offline — no network calls, no doid.obo download required.
The disease normalizer is tested exclusively via the _OVERRIDES dict so that
tests pass without the ~30 MB OBO file.
"""

from unittest.mock import patch

import pytest

from ebs_llm.extractor.normalizer.disease import normalize_disease
from ebs_llm.extractor.normalizer.geo import normalize_location


# ── Disease normalizer ────────────────────────────────────────────────────────


class TestDiseaseNormalizer:
    def test_exact_override(self):
        disease_id, normalized = normalize_disease("mpox")
        assert disease_id == "DOID:13250"
        assert normalized is True

    def test_case_insensitive_override(self):
        disease_id, normalized = normalize_disease("Mpox")
        assert disease_id == "DOID:13250"
        assert normalized is True

    def test_dengue_override(self):
        disease_id, normalized = normalize_disease("dengue fever")
        assert disease_id == "DOID:12205"
        assert normalized is True

    def test_mers_cov_override(self):
        disease_id, normalized = normalize_disease("MERS-CoV")
        assert disease_id == "DOID:0080642"
        assert normalized is True

    def test_covid19_variants(self):
        for name in ["COVID-19", "covid19", "SARS-CoV-2"]:
            disease_id, normalized = normalize_disease(name)
            assert disease_id == "DOID:0080600", f"Failed for {name!r}"
            assert normalized is True

    def test_unknown_disease_returns_none(self):
        # Patch _get_lookup to return empty dict so we only test override path
        with patch("ebs_llm.extractor.normalizer.disease._get_lookup", return_value={}):
            disease_id, normalized = normalize_disease("some_completely_unknown_pathogen_xyz")
        assert disease_id is None
        assert normalized is False

    def test_returns_tuple(self):
        result = normalize_disease("cholera")
        assert isinstance(result, tuple)
        assert len(result) == 2


# ── Geographic normalizer ─────────────────────────────────────────────────────


class TestGeoNormalizer:
    def test_exact_country_name(self):
        code, normalized = normalize_location("France")
        assert code == "FR"
        assert normalized is True

    def test_case_insensitive(self):
        code, normalized = normalize_location("BRAZIL")
        assert code == "BR"
        assert normalized is True

    def test_alpha2_passthrough(self):
        code, normalized = normalize_location("DE")
        assert code == "DE"
        assert normalized is True

    def test_alpha3_lookup(self):
        code, normalized = normalize_location("DEU")
        assert code == "DE"
        assert normalized is True

    def test_drc_override(self):
        for name in ["DRC", "dr congo", "Congo-Kinshasa"]:
            code, normalized = normalize_location(name)
            assert code == "CD", f"Failed for {name!r}"
            assert normalized is True

    def test_usa_variants(self):
        for name in ["USA", "United States", "United States of America"]:
            code, normalized = normalize_location(name)
            assert code == "US", f"Failed for {name!r}"
            assert normalized is True

    def test_uk_variants(self):
        for name in ["UK", "Great Britain"]:
            code, normalized = normalize_location(name)
            assert code == "GB", f"Failed for {name!r}"
            assert normalized is True

    def test_fuzzy_match(self):
        # pycountry fuzzy search handles common WHO DON variants
        code, normalized = normalize_location("Viet Nam")
        assert code == "VN"
        assert normalized is True

    def test_unknown_location_returns_none(self):
        code, normalized = normalize_location("Neverland")
        assert code is None
        assert normalized is False

    def test_returns_tuple(self):
        result = normalize_location("Germany")
        assert isinstance(result, tuple)
        assert len(result) == 2


# ── EpiEvent model fields ─────────────────────────────────────────────────────


class TestNormalizedEpiEvent:
    def test_epi_event_has_no_normalizer_fields(self):
        from ebs_llm.schemas import EpiEvent

        e = EpiEvent(disease="dengue", location="Brazil", date_start="2026-01-01")
        assert not hasattr(e, "disease_id")
        assert not hasattr(e, "country_code")

    def test_normalized_event_defaults_none(self):
        from ebs_llm.schemas import NormalizedEpiEvent

        e = NormalizedEpiEvent(disease="dengue", location="Brazil", date_start="2026-01-01")
        assert e.disease_id is None
        assert e.country_code is None

    def test_normalized_event_can_be_set(self):
        from ebs_llm.schemas import NormalizedEpiEvent

        e = NormalizedEpiEvent(
            disease="dengue",
            location="Brazil",
            date_start="2026-01-01",
            disease_id="DOID:12205",
            country_code="BR",
        )
        assert e.disease_id == "DOID:12205"
        assert e.country_code == "BR"