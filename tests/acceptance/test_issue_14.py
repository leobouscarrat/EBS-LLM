"""Acceptance tests for issue #14 (PR #24) — one test per acceptance criterion.

Issue #14 acceptance criteria (verbatim):
  1. `datasets` (HuggingFace) added to dependencies if necessary, or direct
     loading via `requests`
  2. French names resolve: "grippe aviaire", "choléra", "rougeole" → correct DOID
  3. Spanish names resolve: "ébola", "cólera" → correct DOID
  4. "h5n1" → appropriate DOID (override)
  5. "nipah" → DOID:0050192 (not DOID:0050175)
  6. "plague" → DOID:3482 (not DOID:0050157)
  7. `normalized: bool` preserved — False only when no source matches
  8. Diagnostic script (`scripts/check_doid_overrides.py` or equivalent)
     updated to validate coverage
  9. `uv run pytest` passes
 10. `uv run ruff check src/` clean

All tests are offline: the multilingual index and OBO lookup are stubbed via
the module caches, so no network call is ever made.
"""

import subprocess
from pathlib import Path

import pytest

from ebs_llm.extractor.normalizer import disease as dz

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _reset_caches():
    dz.clear_caches()
    yield
    dz.clear_caches()


def _stub_sources(multilingual=None, obo=None):
    """Stub the multilingual index and the OBO lookup with fixed values."""
    dz._multilingual = multilingual if multilingual is not None else {}
    dz._multilingual_folded = {}
    dz._lookup = obo if obo is not None else {}


# ── Criterion 1: dependency question resolved (no HF `datasets` needed) ──────


class TestCriterion1Dependency:
    def test_no_hf_datasets_dependency_added(self):
        """The issue allowed either `datasets` in pyproject or direct loading
        via `requests`/`urllib`. The PR loads Wikidata via `urllib` (stdlib),
        so `datasets` must NOT be a dependency."""
        pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        assert '"datasets"' not in pyproject
        assert '"requests"' not in pyproject

    def test_wikidata_loaded_via_stdlib_urllib(self):
        """Direct loading without new dependencies: urllib is used, not the
        HF `datasets` library."""
        source = (REPO_ROOT / "src/ebs_llm/extractor/normalizer/disease.py").read_text(
            encoding="utf-8"
        )
        assert "import urllib.request" in source
        assert "import datasets" not in source


# ── Criterion 2: French names resolve ─────────────────────────────────────────


class TestCriterion2FrenchNames:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("grippe aviaire", "DOID:4492"),
            ("choléra", "DOID:1498"),
            ("rougeole", "DOID:8622"),
        ],
    )
    def test_french_name_resolves(self, name, expected):
        _stub_sources()
        got, normalized = dz.normalize_disease(name)
        assert got == expected
        assert normalized is True


# ── Criterion 3: Spanish names resolve ────────────────────────────────────────


class TestCriterion3SpanishNames:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("ébola", "DOID:4325"),
            ("cólera", "DOID:1498"),
        ],
    )
    def test_spanish_name_resolves(self, name, expected):
        _stub_sources()
        got, normalized = dz.normalize_disease(name)
        assert got == expected
        assert normalized is True


# ── Criterion 4: h5n1 override ────────────────────────────────────────────────


class TestCriterion4H5n1:
    def test_h5n1_resolves_to_avian_influenza(self):
        _stub_sources()
        got, normalized = dz.normalize_disease("h5n1")
        assert got == "DOID:4492"  # avian influenza
        assert normalized is True


# ── Criterion 5: nipah → DOID:0050192, never DOID:0050175 ─────────────────────


class TestCriterion5Nipah:
    def test_nipah_correct_doid(self):
        _stub_sources()
        got, normalized = dz.normalize_disease("nipah")
        assert got == "DOID:0050192"
        assert normalized is True

    def test_nipah_never_tick_borne_encephalitis(self):
        _stub_sources()
        got, _ = dz.normalize_disease("nipah")
        assert got != "DOID:0050175"


# ── Criterion 6: plague → DOID:3482, never DOID:0050157 ───────────────────────


class TestCriterion6Plague:
    def test_plague_correct_doid(self):
        _stub_sources()
        got, normalized = dz.normalize_disease("plague")
        assert got == "DOID:3482"
        assert normalized is True

    def test_plague_never_cryptogenic_organizing_pneumonia(self):
        _stub_sources()
        got, _ = dz.normalize_disease("plague")
        assert got != "DOID:0050157"


# ── Criterion 7: normalized flag semantics ────────────────────────────────────


class TestCriterion7NormalizedFlag:
    def test_normalized_false_when_nothing_matches(self):
        """With empty sources, an unknown name must give (None, False)."""
        _stub_sources(multilingual={}, obo={})
        got, normalized = dz.normalize_disease("zzz-not-a-disease-zzz")
        assert got is None
        assert normalized is False

    def test_normalized_true_when_override_matches(self):
        _stub_sources(multilingual={}, obo={})
        got, normalized = dz.normalize_disease("h5n1")
        assert got is not None
        assert normalized is True


# ── Criterion 8: diagnostic script validates coverage ─────────────────────────


class TestCriterion8DiagnosticScript:
    def test_script_exists_and_exits_zero_offline(self):
        script = REPO_ROOT / "scripts/check_doid_overrides.py"
        assert script.exists()
        result = subprocess.run(
            ["uv", "run", "python", str(script), "--skip-network"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    def test_script_validates_who_don_sample_terms(self):
        script = (REPO_ROOT / "scripts/check_doid_overrides.py").read_text(encoding="utf-8")
        for term in ("grippe aviaire", "choléra", "rougeole", "ébola", "cólera", "h5n1", "nipah", "plague"):
            assert term in script


# ── Criterion 9: full test suite passes ───────────────────────────────────────


class TestCriterion9Pytest:
    def test_full_suite_passes(self):
        result = subprocess.run(
            ["uv", "run", "pytest", "-q", "--ignore=tests/acceptance"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=240,
        )
        assert result.returncode == 0, result.stdout + result.stderr


# ── Criterion 10: ruff clean ──────────────────────────────────────────────────


class TestCriterion10Ruff:
    def test_ruff_check_src_clean(self):
        result = subprocess.run(
            ["uv", "run", "ruff", "check", "src/"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
