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
        # Formal UN / WHO spellings are matched by country-converter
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


# ── Geographic normalizer V2 (issue #13) ──────────────────────────────────────


class TestGeoNormalizerV2Bugs:
    """Known V1 bugs — each of these returns a wrong value or None on V1."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Republic of Korea", "KR"),
            ("Iran (Islamic Republic of)", "IR"),
            ("Allemagne", "DE"),
            ("États-Unis", "US"),
            ("Wuhan", "CN"),
            ("Riyadh", "SA"),
            ("North Kivu", "CD"),
        ],
    )
    def test_v1_bugs_are_fixed(self, raw, expected):
        code, normalized = normalize_location(raw)
        assert code == expected, f"{raw!r} → {code!r}, expected {expected!r}"
        assert normalized is True


class TestGeoNormalizerV2Multilingual:
    """French and Spanish names commonly seen in WHO / ProMED feeds."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Allemagne", "DE"),
            ("États-Unis", "US"),
            ("España", "ES"),
            ("Alemania", "DE"),
            ("Estados Unidos", "US"),
            ("Chine", "CN"),
            ("Royaume-Uni", "GB"),
            ("République démocratique du Congo", "CD"),
            ("Brasil", "BR"),
        ],
    )
    def test_multilingual_country_names(self, raw, expected):
        code, normalized = normalize_location(raw)
        assert code == expected, f"{raw!r} → {code!r}, expected {expected!r}"
        assert normalized is True

    def test_accent_insensitive_lookup(self):
        # No need for the caller to have preserved diacritics.
        assert normalize_location("Etats-Unis")[0] == "US"
        assert normalize_location("Espana")[0] == "ES"


class TestGeoNormalizerV2Cities:
    """City → country resolution via geonamescache."""

    @pytest.mark.parametrize(
        ("city", "expected"),
        [
            ("Wuhan", "CN"),
            ("Riyadh", "SA"),
            ("Karachi", "PK"),
            ("Kinshasa", "CD"),
            ("Lagos", "NG"),
            ("Nairobi", "KE"),
            ("Dakar", "SN"),
        ],
    )
    def test_major_who_cities_resolve_to_country(self, city, expected):
        code, normalized = normalize_location(city)
        assert code == expected, f"{city!r} → {code!r}, expected {expected!r}"
        assert normalized is True

    def test_city_inside_longer_string_resolves(self):
        # Extraction sometimes returns "a district of Wuhan, China" style values.
        assert normalize_location("Wuhan Province")[0] == "CN"


class TestGeoNormalizerV2Regions:
    """Sub-national regions frequent in WHO DON, resolved via overrides."""

    @pytest.mark.parametrize(
        ("region", "expected"),
        [
            ("North Kivu", "CD"),
            ("South Kivu", "CD"),
            ("Équateur province", "CD"),
            ("Ituri", "CD"),
            ("Haut-Katanga", "CD"),
            ("Kasaï", "CD"),
            ("Hejaz", "SA"),
            ("Sindh", "PK"),
        ],
    )
    def test_regions_resolve_to_country(self, region, expected):
        code, normalized = normalize_location(region)
        assert code == expected, f"{region!r} → {code!r}, expected {expected!r}"
        assert normalized is True


class TestGeoNormalizerV2Priority:
    """Resolution order is: overrides → country-converter → geonamescache → None."""

    def test_override_beats_country_converter(self):
        # country-converter matches the bare "Congo" regex to the *Republic* of
        # the Congo; the explicit override table must win.
        assert normalize_location("project Congo")[0] == "CD"

    def test_country_converter_beats_geonamescache(self):
        # "Guinea" is also a city in Nigeria (pop < threshold, so the city
        # index never sees it) — the country lookup must run first anyway.
        assert normalize_location("Guinea")[0] == "GN"
        assert normalize_location("Niger")[0] == "NE"
        assert normalize_location("Nigeria")[0] == "NG"

    def test_no_substring_match_on_short_names(self):
        # "Niger" must not be found inside "Nigeria" (and vice versa): each is
        # matched as a whole token, and the longest keyword wins.
        assert normalize_location("Nigeria")[0] == "NG"
        assert normalize_location("Niger")[0] == "NE"

    def test_demonym_resolves_via_country_keyword(self):
        # Demonyms in news copy are common; the keyword pass resolves them.
        assert normalize_location("Nigeriana")[0] == "NG"

    def test_unknown_word_still_returns_none(self):
        assert normalize_location("Neverlandia")[0] is None

    @pytest.mark.parametrize("region", ["West Africa", "Horn of Africa", "Sub-Saharan Africa"])
    def test_continental_mentions_are_not_south_africa(self, region):
        # Regression: the country-keyword pass used to map "Africa" → ZA.
        assert normalize_location(region)[0] is None

    def test_punjab_defaults_to_india(self):
        # IN/PK ambiguous; WHO DON copy means the Indian state by default.
        assert normalize_location("Punjab")[0] == "IN"
        assert normalize_location("Punjab, Pakistan")[0] == "PK"

    def test_neverland_is_still_none(self):
        assert normalize_location("Neverland") == (None, False)


class TestGeoNormalizerEdgeCases:
    def test_empty_string_returns_none(self):
        assert normalize_location("") == (None, False)
        assert normalize_location("   ") == (None, False)

    def test_none_is_tolerated(self):
        assert normalize_location(None) == (None, False)  # type: ignore[arg-type]

    def test_upstream_worker_contract_unchanged(self):
        """The worker only consumes (code, bool) — V2 must keep that shape."""
        from ebs_llm.workers.normalizer import NormalizerWorker

        country_code, flag = normalize_location("Republic of Korea")
        assert country_code == "KR"
        assert flag is True
        assert NormalizerWorker.output_stage == "scored"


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