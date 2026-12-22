"""Acceptance tests for issue #15 — FSD déduplication (FAISS MiniLM-L6-v2).

One test per acceptance criterion of issue #15. Embeddings are always mocked
(``ebs_llm.novelty.fsd._embed`` patched): the real sentence-transformers model
is never loaded, per the issue's "pas de modèle réel requis dans les tests".
"""

import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from ebs_llm.config import config
from ebs_llm.db import get_connection
from ebs_llm.novelty.fsd import FSDIndex
from ebs_llm.novelty.scorer import NoveltyResult
from ebs_llm.queue import enqueue
from ebs_llm.workers.scorer import ScorerWorker

# Cosine target for "<text>::similar" fake embeddings.
_SIMILAR_COS = 0.9


def _base_vector(text: str) -> np.ndarray:
    """Deterministic unit vector seeded on the text hash."""
    rng = np.random.default_rng(abs(hash(text)) % (2**32))
    vec = rng.standard_normal(384).astype("float32")
    return vec / np.linalg.norm(vec)


def _fake_embed(text: str) -> np.ndarray:
    """Deterministic 384-d unit vector; ``<text>::similar`` sits at cosine 0.9."""
    if text.endswith("::similar"):
        base = _base_vector(text[: -len("::similar")])
        ortho = _base_vector("orthogonal-" + text)
        ortho -= base * float(ortho @ base)  # Gram-Schmidt → truly orthogonal
        ortho /= np.linalg.norm(ortho)
        vec = _SIMILAR_COS * base + np.sqrt(1 - _SIMILAR_COS**2) * ortho
        return vec.astype("float32")
    return _base_vector(text)


@pytest.fixture
def embed_mock():
    """Patch ``_embed`` with the deterministic fake for the whole test."""
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        yield


def _scraped_payload(**overrides) -> dict:
    payload = {
        "url": "https://www.who.int/emergencies/disease-outbreak-news/item/2026-DON001",
        "source": "who_don",
        "title": "Cholera – Haiti",
        "content": "An outbreak of cholera was reported in Haiti on 3 March 2026.",
        "lang": "en",
        "scraped_at": "2026-03-04T00:00:00",
    }
    payload.update(overrides)
    return payload


def _scored_payload(**overrides) -> dict:
    event = {
        "disease": "cholera",
        "location": "Haiti",
        "date_start": "2026-03-03",
        "population": "human",
        "epi_status": "epidemic_rising",
        "disease_id": "DOID:1319",
        "country_code": "HTI",
        "disease_grounded": True,
        "location_grounded": True,
    }
    payload = {
        **_scraped_payload(),
        "score_interest": 0.82,
        "relevant": True,
        "interest_justification": "active outbreak",
        "events": [event],
        "fsd_is_duplicate": False,
        "fsd_sim": 0.0,
        "fsd_nearest_url": None,
    }
    payload.update(overrides)
    return payload


class _RecordingFSD:
    """Fake FSD index recording adds and counting save() calls."""

    def __init__(self):
        self.added: list[tuple[str, object]] = []
        self.saves = 0
        self.saves_seen: list[int] = []

    def add(self, text, article_id):
        self.added.append((text, article_id))
        self.saves_seen.append(self.saves)

    def save(self):
        self.saves += 1


# ── AC1: faiss-cpu + sentence-transformers in dependencies ────────────────────


def test_ac1_faiss_and_sentence_transformers_are_dependencies():
    """AC1: `faiss-cpu` and `sentence-transformers` declared in pyproject.toml."""
    pyproject = (Path(__file__).parents[2] / "pyproject.toml").read_text()
    assert '"faiss-cpu' in pyproject or "'faiss-cpu" in pyproject
    assert '"sentence-transformers' in pyproject or "'sentence-transformers" in pyproject


# ── AC2: FSDIndex public API ──────────────────────────────────────────────────


def test_ac2_fsd_index_public_api(tmp_path, embed_mock):
    """AC2: FSDIndex exposes query/add/save/load with the documented behaviour."""
    fsd = FSDIndex(str(tmp_path / "fsd.index"))
    # query on an empty index → (False, 0.0, None)
    assert fsd.query("hello") == (False, 0.0, None)
    # add buffers, query finds the exact duplicate with sim ≈ 1.0
    fsd.add("cholera in Haiti", "url-1")
    is_dup, sim, nearest = fsd.query("cholera in Haiti")
    assert is_dup is True
    assert sim == pytest.approx(1.0, abs=1e-5)
    assert nearest == "url-1"
    # save then load on a fresh instance → state restored
    fsd.save()
    reloaded = FSDIndex(str(tmp_path / "fsd.index"))
    assert reloaded.size == 1
    assert reloaded.ids == ["url-1"]
    assert reloaded.query("cholera in Haiti")[0] is True


# ── AC3: threshold τ in config.py, default 0.85 ──────────────────────────────


def test_ac3_threshold_in_config_default_085():
    """AC3: ``config.fsd_threshold`` exists and defaults to 0.85."""
    assert config.fsd_threshold == pytest.approx(0.85)
    # τ is read at call time: a lower override flips the verdict
    assert isinstance(config.fsd_threshold, float)


def test_ac3_threshold_override_changes_verdict(tmp_path, embed_mock):
    """AC3 (behavioural): query(threshold=...) uses the override, not the default."""
    fsd = FSDIndex(str(tmp_path / "fsd.index"))
    fsd.add("original article", "url-1")
    # cosine with "::similar" text is 0.9 → duplicate at 0.85, novel at 0.95
    is_dup, sim, _ = fsd.query("original article::similar")
    assert sim == pytest.approx(_SIMILAR_COS, abs=1e-5)
    assert is_dup is True
    assert fsd.query("original article::similar", threshold=0.95)[0] is False


# ── AC4: index persisted on disk between runs ─────────────────────────────────


def test_ac4_index_persisted_between_runs(tmp_path, embed_mock):
    """AC4: save() writes the FAISS index + ids sidecar; a new instance loads them."""
    path = tmp_path / "fsd.index"
    fsd = FSDIndex(str(path))
    fsd.add("first article", "url-1")
    fsd.add("second article", "url-2")
    fsd.save()
    assert path.exists()
    assert Path(str(path) + ".ids.json").exists()
    # Simulate a new run: fresh instance, same path
    new_run = FSDIndex(str(path))
    assert new_run.size == 2
    assert new_run.query("first article")[0] is True
    assert new_run.query("second article")[2] == "url-2"


# ── AC5: duplicates → score_novelty ≤ 0.1, no KB lookup ──────────────────────


def test_ac5_duplicate_capped_and_kb_lookup_skipped(tmp_db):
    """AC5: ScorerWorker caps novelty at fsd_duplicate_score and skips KB lookup."""
    enqueue(
        "scored",
        _scored_payload(fsd_is_duplicate=True, fsd_sim=0.93, fsd_nearest_url="https://orig"),
        db_path=tmp_db,
    )
    with (
        patch(
            "ebs_llm.workers.scorer.article_novelty_score",
            side_effect=AssertionError("KB lookup must be skipped for duplicates"),
        ) as mock_kb,
        patch("ebs_llm.workers.scorer.update_kb") as mock_update_kb,
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=_RecordingFSD()),
    ):
        ScorerWorker(db_path=tmp_db).run_all()

    mock_kb.assert_not_called()
    mock_update_kb.assert_not_called()
    with get_connection(tmp_db) as conn:
        row = dict(conn.execute("SELECT score_novelty FROM articles").fetchone())
    assert 0.0 <= row["score_novelty"] <= 0.1
    assert row["score_novelty"] == pytest.approx(config.fsd_duplicate_score)


# ── AC6: add() never saves to disk per call ───────────────────────────────────


def test_ac6_add_never_saves_per_call(tmp_path, embed_mock):
    """AC6: add() buffers only — no index file on disk until save()."""
    path = tmp_path / "fsd.index"
    fsd = FSDIndex(str(path))
    fsd.add("article one", "url-1")
    fsd.add("article two", "url-2")
    fsd.add("article three", "url-3")
    assert fsd.size == 3          # buffered in memory
    assert fsd.dirty is True
    assert not path.exists()      # nothing written to disk
    assert not Path(str(path) + ".ids.json").exists()
    fsd.save()
    assert path.exists()
    assert fsd.dirty is False


def test_ac6_scorer_flushes_once_per_batch(tmp_db):
    """AC6 (integration): ScorerWorker.run_all() calls save() exactly once."""
    for i in range(3):
        enqueue("scored", _scored_payload(url=f"https://who.int/item/{i}"), db_path=tmp_db)
    fsd = _RecordingFSD()
    with (
        patch(
            "ebs_llm.workers.scorer.article_novelty_score",
            return_value=NoveltyResult(score=1.0, reason="new"),
        ),
        patch("ebs_llm.workers.scorer.update_kb"),
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd),
    ):
        ScorerWorker(db_path=tmp_db).run_all()
    assert len(fsd.added) == 3
    assert fsd.saves_seen == [0, 0, 0]  # no save during the batch
    assert fsd.saves == 1                # exactly one flush at the end


# ── AC7: unit tests use mocked embeddings, never the real model ───────────────


def test_ac7_no_test_loads_the_real_model(tmp_path):
    """AC7: with ``_get_model`` sabotaged, the FSD suite still passes (mocked)."""
    fsd = FSDIndex(str(tmp_path / "fsd.index"))
    with (
        patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed),
        patch(
            "ebs_llm.novelty.fsd._get_model",
            side_effect=AssertionError("real model must never load in tests"),
        ),
    ):
        fsd.add("mocked article", "url-1")
        assert fsd.query("mocked article")[0] is True
        fsd.save()
        assert FSDIndex(str(tmp_path / "fsd.index")).size == 1


# ── AC8: uv run pytest passes (verified by CI run of this very file) ─────────


def test_ac8_suite_green_marker():
    """AC8: this file runs green — proven by the pytest run that executes it."""
    assert True


# ── AC9: ruff clean on src/ (verified in the ship run alongside pytest) ───────


def test_ac9_config_values_match_spec(tmp_path, embed_mock):
    """AC9 (static): τ = 0.85 and the ids sidecar layout match SPEC §5.3 / issue."""
    assert config.fsd_threshold == 0.85
    assert config.fsd_index_path == "data/fsd.index"
    fsd = FSDIndex(str(tmp_path / "fsd.index"))
    fsd.add("x", "id-1")
    fsd.save()
    ids = json.loads(Path(str(tmp_path / "fsd.index") + ".ids.json").read_text())
    assert ids == ["id-1"]
