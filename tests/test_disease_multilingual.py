"""Tests for the multilingual disease-name index (V2a).

All tests are offline: every multilingual source is mocked, and the loader is
exercised through an injected HTTP shim so no network call is ever made.

The index maps ``{normalized_name, lang: DOID}``. Lookup order is documented in
``ebs_llm.extractor.normalizer.disease``: overrides → same-language match →
any-language match → OBO exact → OBO substring.
"""

import json
from unittest.mock import patch

import pytest

from ebs_llm.extractor.normalizer import disease as dz

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_caches():
    """Every test starts with empty module caches so mocks are honoured."""
    dz.clear_caches()
    yield
    dz.clear_caches()


def _sparql_response(rows: list[tuple[str, str, str]]) -> dict:
    """Build a SPARQL-JSON payload from ``(code, label, lang)`` triples."""
    return {
        "head": {"vars": ["code", "lab"]},
        "results": {
            "bindings": [
                {
                    "code": {"type": "literal", "value": code},
                    "lab": {"type": "literal", "value": label, "xml:lang": lang},
                }
                for code, label, lang in rows
            ]
        },
    }


# ── normalize_key ────────────────────────────────────────────────────────────


class TestNormalizeKey:
    def test_lowercases(self):
        assert dz.normalize_key("Choléra") == "choléra"

    def test_strips_accents_when_asked(self):
        assert dz.normalize_key("Choléra", fold_accents=True) == "cholera"

    def test_collapses_whitespace_and_dashes(self):
        assert dz.normalize_key("  Ebola   virus — disease ") == "ebola virus disease"

    def test_keeps_accents_by_default(self):
        assert dz.normalize_key("ébola") != "ebola"


# ── Multilingual source loading ──────────────────────────────────────────────


class TestLoadWikidataLabels:
    def test_parses_rows_into_lang_keyed_entries(self):
        payload = _sparql_response(
            [
                ("DOID:4492", "grippe aviaire", "fr"),
                ("DOID:1498", "choléra", "fr"),
                ("DOID:1498", "cólera", "es"),
            ]
        )
        fetcher = lambda _lang: payload  # noqa: E731
        entries = dz.collect_wikidata_labels(fetch=fetcher, languages=("fr", "es"))

        assert entries[("grippe aviaire", "fr")] == "DOID:4492"
        assert entries[("choléra", "fr")] == "DOID:1498"
        assert entries[("cólera", "es")] == "DOID:1498"

    def test_skips_rows_without_doid_prefix(self):
        payload = _sparql_response([("ORPHA:123", "grippe aviaire", "fr")])
        entries = dz.collect_wikidata_labels(fetch=lambda _l: payload, languages=("fr",))
        assert entries == {}

    def test_survives_a_failing_language(self):
        """A 5xx for one language must not discard the others."""

        def fetcher(lang: str):
            if lang == "ar":
                return None
            return _sparql_response([("DOID:01", "choléra", lang)])

        entries = dz.collect_wikidata_labels(fetch=fetcher, languages=("fr", "ar", "es"))
        assert entries[("choléra", "fr")] == "DOID:01"
        assert entries[("choléra", "es")] == "DOID:01"

    def test_returns_empty_dict_when_all_languages_fail(self):
        entries = dz.collect_wikidata_labels(fetch=lambda _l: None, languages=("fr", "es"))
        assert entries == {}


class TestMultilingualIndexCache:
    def test_writes_cache_file_and_reloads_it(self, tmp_path):
        cache = tmp_path / "disease_multilingual.json"
        payload = _sparql_response([("DOID:4492", "grippe aviaire", "fr")])

        with patch.object(dz, "_MULTILINGUAL_CACHE_PATH", cache):
            entries = dz.load_multilingual_index(
                fetch=lambda _l: payload, languages=("fr",), refresh=True
            )
            assert entries[("grippe aviaire", "fr")] == "DOID:4492"
            assert cache.exists()

            stored = json.loads(cache.read_text(encoding="utf-8"))
            assert stored["fr"]["grippe aviaire"] == "DOID:4492"

            # Second call must read the cache and never touch the network.
            def boom(_lang):  # noqa: ANN001
                raise AssertionError("network must not be hit when cache is fresh")

            again = dz.load_multilingual_index(fetch=boom, languages=("fr",), refresh=False)
            assert again[("grippe aviaire", "fr")] == "DOID:4492"

    def test_refresh_bypasses_cache(self, tmp_path):
        cache = tmp_path / "disease_multilingual.json"
        cache.write_text(json.dumps({"fr": {"stale name": "DOID:9"}}), encoding="utf-8")
        payload = _sparql_response([("DOID:4492", "grippe aviaire", "fr")])

        with patch.object(dz, "_MULTILINGUAL_CACHE_PATH", cache):
            entries = dz.load_multilingual_index(
                fetch=lambda _l: payload, languages=("fr",), refresh=True
            )
        assert ("stale name", "fr") not in entries
        assert entries[("grippe aviaire", "fr")] == "DOID:4492"

    def test_corrupt_cache_is_ignored_not_fatal(self, tmp_path):
        cache = tmp_path / "disease_multilingual.json"
        cache.write_text("{not json", encoding="utf-8")
        payload = _sparql_response([("DOID:1498", "choléra", "fr")])

        with patch.object(dz, "_MULTILINGUAL_CACHE_PATH", cache):
            entries = dz.load_multilingual_index(
                fetch=lambda _l: payload, languages=("fr",), refresh=False
            )
        assert entries[("choléra", "fr")] == "DOID:1498"


# ── Language identification ──────────────────────────────────────────────────


class TestDetectLanguage:
    @pytest.mark.parametrize(
        "name,expected",
        [
            ("grippe aviaire", "fr"),
            ("choléra", "fr"),
            ("rougeole", "fr"),
            ("ébola", "es"),
            ("cólera", "es"),
            ("طاعون", "ar"),
            ("حمى الضنك", "ar"),
            ("plague", "en"),
            ("nipah", "en"),
        ],
    )
    def test_detects_script_and_diacritics(self, name, expected):
        assert dz.detect_language(name) == expected

    def test_falls_back_to_any_for_unknown(self):
        assert dz.detect_language("xyzzy") == "en"

    def test_explicit_language_wins(self):
        assert dz.guess_language("choléra", explicit="es") == "es"


# ── normalize_disease: V2a behaviour ─────────────────────────────────────────


def _patch_multilingual(mapping: dict[tuple[str, str], str]):
    """Patch the multilingual index with an in-memory mapping."""

    def fake_index(refresh: bool = False):  # noqa: ARG001
        return dict(mapping)

    return patch.object(dz, "_get_multilingual_index", lambda: fake_index())


class TestMultilingualLookup:
    @pytest.mark.parametrize(
        "name,expected",
        [
            ("grippe aviaire", "DOID:4492"),
            ("choléra", "DOID:1498"),
            ("rougeole", "DOID:8622"),
        ],
    )
    def test_french_names_resolve(self, name, expected):
        with (
            _patch_multilingual(
                {
                    ("grippe aviaire", "fr"): "DOID:4492",
                    ("choléra", "fr"): "DOID:1498",
                    ("rougeole", "fr"): "DOID:8622",
                }
            ),
            patch.object(dz, "_get_lookup", return_value={}),
        ):
            disease_id, normalized = dz.normalize_disease(name)
        assert (disease_id, normalized) == (expected, True)

    @pytest.mark.parametrize(
        "name,expected",
        [
            ("ébola", "DOID:4325"),
            ("cólera", "DOID:1498"),
        ],
    )
    def test_spanish_names_resolve(self, name, expected):
        with (
            _patch_multilingual({("ébola", "es"): "DOID:4325", ("cólera", "es"): "DOID:1498"}),
            patch.object(dz, "_get_lookup", return_value={}),
        ):
            disease_id, normalized = dz.normalize_disease(name)
        assert (disease_id, normalized) == (expected, True)

    def test_arabic_name_resolves(self):
        with (
            _patch_multilingual({("طاعون", "ar"): "DOID:3482"}),
            patch.object(dz, "_get_lookup", return_value={}),
        ):
            disease_id, normalized = dz.normalize_disease("طاعون")
        assert (disease_id, normalized) == ("DOID:3482", True)

    def test_accent_folding_bridge(self):
        """An unaccented input still matches an accented multilingual entry."""
        with (
            _patch_multilingual({("choléra", "fr"): "DOID:1498"}),
            patch.object(dz, "_get_lookup", return_value={}),
        ):
            disease_id, normalized = dz.normalize_disease("Cholera")
        assert (disease_id, normalized) == ("DOID:1498", True)

    def test_same_language_preferred_over_other_language(self):
        """When two languages disagree, the detected language wins."""
        mapping = {("peste", "fr"): "DOID:3482", ("peste", "es"): "DOID:9999"}
        with _patch_multilingual(mapping), patch.object(dz, "_get_lookup", return_value={}):
            disease_id, _ = dz.normalize_disease("peste")  # detected as fr
        assert disease_id == "DOID:3482"

    def test_unmatched_returns_none_and_false(self):
        with _patch_multilingual({}), patch.object(dz, "_get_lookup", return_value={}):
            disease_id, normalized = dz.normalize_disease("some_unknown_pathogen_xyz")
        assert (disease_id, normalized) == (None, False)


# ── Corrected overrides (regressions found in V1) ────────────────────────────


class TestCorrectedOverrides:
    @pytest.mark.parametrize(
        "name,expected",
        [
            # AC: nipah must not resolve to DOID:0050175 (tick-borne encephalitis)
            ("nipah", "DOID:0050192"),
            ("nipah virus infection", "DOID:0050192"),
            # AC: plague must not resolve to DOID:3482's neighbours by accident,
            # and must never resolve to DOID:0050157.
            ("plague", "DOID:3482"),
            ("peste", "DOID:3482"),
            # AC: h5n1 override present (absent from doid.obo)
            ("h5n1", "DOID:4492"),
            ("H5N1", "DOID:4492"),
            # anthrax: 0050039 is oropharyngeal anthrax, not anthrax
            ("anthrax", "DOID:7427"),
            # regressions: mpox pointed at DOID:13250 ("diarrhea")
            ("mpox", "DOID:3292"),
            ("monkeypox", "DOID:3292"),
            # regressions: obsolete / non-existent DOIDs
            ("marburg", "DOID:4327"),
            ("marburg virus disease", "DOID:4327"),
            ("lassa fever", "DOID:9537"),
            ("leptospirosis", "DOID:2297"),
        ],
    )
    def test_override_ids(self, name, expected):
        with patch.object(dz, "_get_lookup", return_value={}):
            disease_id, normalized = dz.normalize_disease(name)
        assert (disease_id, normalized) == (expected, True)

    def test_nipah_never_returns_tick_borne_encephalitis(self):
        with patch.object(dz, "_get_lookup", return_value={}):
            disease_id, _ = dz.normalize_disease("nipah")
        assert disease_id != "DOID:0050175"

    def test_plague_never_returns_cryptogenic_organizing_pneumonia(self):
        with patch.object(dz, "_get_lookup", return_value={}):
            disease_id, _ = dz.normalize_disease("plague")
        assert disease_id == "DOID:3482"
        assert disease_id != "DOID:0050157"


# ── Lookup order and V1 non-regression ───────────────────────────────────────


class TestLookupOrder:
    def test_overrides_beat_multilingual(self):
        with _patch_multilingual({("nipah", "en"): "DOID:0050175"}):
            disease_id, _ = dz.normalize_disease("nipah")
        assert disease_id == "DOID:0050192"

    def test_multilingual_beats_obo_substring(self):
        with (
            _patch_multilingual({("choléra", "fr"): "DOID:1498"}),
            patch.object(dz, "_get_lookup", return_value={"cholera garbage match": "DOID:9999"}),
        ):
            disease_id, _ = dz.normalize_disease("choléra")
        assert disease_id == "DOID:1498"

    def test_obo_exact_still_works_without_multilingual(self):
        with (
            _patch_multilingual({}),
            patch.object(dz, "_get_lookup", return_value={"tuberculosis": "DOID:399"}),
        ):
            disease_id, normalized = dz.normalize_disease("Tuberculosis")
        assert (disease_id, normalized) == ("DOID:399", True)

    def test_obo_substring_still_works_without_multilingual(self):
        with (
            _patch_multilingual({}),
            patch.object(dz, "_get_lookup", return_value={"legionnaires' disease": "DOID:2705"}),
        ):
            disease_id, normalized = dz.normalize_disease("legionnaires")
        assert (disease_id, normalized) == ("DOID:2705", True)

    def test_v1_english_names_unchanged(self):
        """V1 already-resolved WHO DON names must not regress."""
        with _patch_multilingual({}), patch.object(dz, "_get_lookup", return_value={}):
            for name, expected in [
                ("dengue fever", "DOID:12205"),
                ("MERS-CoV", "DOID:0080642"),
                ("COVID-19", "DOID:0080600"),
                ("ebola", "DOID:4325"),
                ("cholera", "DOID:1498"),
            ]:
                disease_id, _ = dz.normalize_disease(name)
                assert disease_id == expected, f"regressed on {name!r}"
