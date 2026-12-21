"""Tests for the FSD (First Story Detection) deduplication module.

The embedding model is always mocked (issue #15: "Tests unitaires avec
embeddings mockés — pas de modèle réel requis"). ``_embed`` is replaced by a
deterministic unit vector seeded on the text, so cosine similarity is fully
under the test's control: the *same* text yields the *same* vector, and a text
mapped through ``_SIMILAR`` yields a vector whose cosine with the original is
exactly known.
"""

from unittest.mock import patch

import numpy as np
import pytest

from ebs_llm.config import config
from ebs_llm.novelty.fsd import FSDIndex, get_fsd_index

# Cosine target for every ``_SIMILAR`` pair below.
_SIMILAR_COS = 0.9
# Call counter used to prove a call was *not* made.
_CALLS: dict[str, int] = {}


def _base_vector(text: str) -> np.ndarray:
    """Deterministic unit vector seeded on the text hash."""
    rng = np.random.default_rng(abs(hash(text)) % (2**32))
    vec = rng.standard_normal(384).astype("float32")
    return vec / np.linalg.norm(vec)


def _fake_embed(text: str) -> np.ndarray:
    """Deterministic 384-d unit vector; ``<text>::similar`` sits at cosine 0.9."""
    _CALLS["embed"] = _CALLS.get("embed", 0) + 1
    if text.endswith("::similar"):
        base = _base_vector(text[: -len("::similar")])
        ortho = _base_vector("orthogonal-" + text)
        ortho -= base * float(ortho @ base)  # Gram-Schmidt → truly orthogonal
        ortho /= np.linalg.norm(ortho)
        vec = _SIMILAR_COS * base + np.sqrt(1 - _SIMILAR_COS**2) * ortho
        return vec.astype("float32")
    return _base_vector(text)


@pytest.fixture
def fsd(tmp_path):
    """An empty FSD index backed by a temp path, with embeddings mocked."""
    _CALLS.clear()
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        yield FSDIndex(str(tmp_path / "test.index"))


@pytest.fixture
def saved(tmp_path):
    """An FSD index whose ``_flush`` is spied on (returns the call counter)."""
    _CALLS.clear()
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx = FSDIndex(str(tmp_path / "test.index"))
        with patch.object(idx, "_flush", wraps=idx._flush) as spy:
            yield idx, spy


# ── Empty index ───────────────────────────────────────────────────────────────


def test_empty_index_not_duplicate(fsd):
    """An empty index reports no duplicate and similarity 0.0."""
    is_dup, sim, article_id = fsd.query("any article text")
    assert is_dup is False
    assert sim == 0.0
    assert article_id is None


def test_empty_index_does_not_embed(fsd):
    """Querying an empty index short-circuits before the embedding model runs."""
    fsd.query("any article text")
    assert _CALLS.get("embed", 0) == 0


# ── Exact duplicate ───────────────────────────────────────────────────────────


def test_identical_article_is_duplicate(fsd):
    """Re-querying an indexed text is flagged as a duplicate."""
    text = "Nipah virus outbreak confirmed in Bangladesh — 10 cases."
    fsd.add(text, "https://who.int/article1")
    is_dup, sim, article_id = fsd.query(text)
    assert is_dup is True
    assert sim > 0.99
    assert article_id == "https://who.int/article1"


def test_identical_article_returns_correct_id(fsd):
    """The nearest article id is reported, not just any indexed id."""
    fsd.add("Article A text", "https://who.int/A")
    fsd.add("Article B text", "https://who.int/B")
    is_dup, _, article_id = fsd.query("Article A text")
    assert is_dup is True
    assert article_id == "https://who.int/A"


def test_float_article_ids_are_supported(fsd):
    """Article ids survive a round-trip as-is — ints stay ints, no string coercion."""
    fsd.add("Article with int id", 42)
    is_dup, _, article_id = fsd.query("Article with int id")
    assert is_dup is True
    assert article_id == 42


# ── Different article ─────────────────────────────────────────────────────────


def test_different_article_not_duplicate(fsd):
    """Random unit vectors in 384d are nearly orthogonal — cosine ≈ 0."""
    fsd.add("Nipah virus outbreak in Bangladesh.", "https://who.int/article1")
    is_dup, sim, _ = fsd.query("Cholera rising in South Sudan.")
    assert is_dup is False
    assert sim < 0.85


def test_similar_article_above_threshold_is_duplicate(fsd):
    """A near-identical rewrite (cosine 0.9) at τ=0.85 is a duplicate."""
    fsd.add("Haiti cholera", "https://who.int/orig")
    is_dup, sim, article_id = fsd.query("Haiti cholera::similar")
    assert is_dup is True
    assert sim == pytest.approx(_SIMILAR_COS, abs=1e-5)
    assert article_id == "https://who.int/orig"


def test_similar_article_below_threshold_is_novel(fsd):
    """The same 0.9 neighbour is novel once τ is raised above it (τ is read from config)."""
    fsd.add("Haiti cholera", "https://who.int/orig")
    with patch.object(config, "fsd_threshold", 0.95):
        is_dup, sim, _ = fsd.query("Haiti cholera::similar")
    assert is_dup is False
    assert sim == pytest.approx(_SIMILAR_COS, abs=1e-5)


def test_threshold_defaults_to_config(fsd):
    """``config.fsd_threshold`` drives the verdict (issue #15: default 0.85)."""
    assert config.fsd_threshold == 0.85
    fsd.add("Haiti cholera", "https://who.int/orig")
    is_dup, _, _ = fsd.query("Haiti cholera::similar")
    assert is_dup is True  # 0.9 > 0.85
    with patch.object(config, "fsd_threshold", 0.95):
        assert fsd.query("Haiti cholera::similar")[0] is False


# ── Threshold boundary ────────────────────────────────────────────────────────


def test_same_text_high_threshold(fsd):
    """An exact match beats any threshold below 1.0."""
    text = "Some article text"
    fsd.add(text, "https://example.com/1")
    with patch.object(config, "fsd_threshold", 0.99):
        is_dup, sim, _ = fsd.query(text)
    assert is_dup is True
    assert sim > 0.99


def test_threshold_above_one_never_duplicate(fsd):
    """Threshold > 1.0 can never be met (cosine ∈ [-1, 1])."""
    text = "Some article text"
    fsd.add(text, "https://example.com/1")
    with patch.object(config, "fsd_threshold", 1.01):
        is_dup, _, _ = fsd.query(text)
    assert is_dup is False


# ── Save batching (acceptance criterion: no disk write per add) ───────────────


def test_add_does_not_save_per_call(saved):
    """``add()`` buffers only — no index flush on each article."""
    idx, spy = saved
    for i in range(5):
        idx.add(f"Article {i}", f"https://example.com/{i}")
    assert spy.call_count == 0
    assert idx.size == 5


def test_save_flushes_the_buffered_adds_once(saved, tmp_path):
    """``save()`` writes the buffer to disk in a single flush."""
    idx, spy = saved
    idx.add("Article A", "https://example.com/A")
    idx.add("Article B", "https://example.com/B")
    idx.save()
    assert spy.call_count == 1

    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        reloaded = FSDIndex(str(tmp_path / "test.index"))
    assert reloaded.size == 2
    assert reloaded.ids == ["https://example.com/A", "https://example.com/B"]


def test_save_without_adds_does_not_flush(saved):
    """Saving an unchanged index touches no disk."""
    idx, spy = saved
    idx.save()
    assert spy.call_count == 0


def test_dirty_property_tracks_pending_adds(saved):
    """``dirty`` is False until an add lands and False again after save."""
    idx, _ = saved
    assert idx.dirty is False
    idx.add("Article A", "https://example.com/A")
    assert idx.dirty is True
    idx.save()
    assert idx.dirty is False


def test_query_sees_buffered_adds_before_save(saved):
    """A duplicate is caught within the same batch, before the flush."""
    idx, spy = saved
    idx.add("Ebola outbreak declared in DRC.", "https://example.com/v1")
    is_dup, _, article_id = idx.query("Ebola outbreak declared in DRC.")
    assert is_dup is True
    assert article_id == "https://example.com/v1"
    assert spy.call_count == 0


# ── Persistence ───────────────────────────────────────────────────────────────


def test_saved_index_persists_across_instances(tmp_path):
    """A saved index is reloaded by a fresh process-level instance."""
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx1 = FSDIndex(str(tmp_path / "fsd.index"))
        idx1.add("Article X", "https://example.com/X")
        idx1.save()
        assert idx1.size == 1

        idx2 = FSDIndex(str(tmp_path / "fsd.index"))
        assert idx2.size == 1
        assert idx2.ids == ["https://example.com/X"]
        assert idx2.query("Article X")[0] is True


def test_unsaved_adds_are_not_persisted(tmp_path):
    """Adds never flushed by ``save()`` are lost on reload (buffering is real)."""
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx1 = FSDIndex(str(tmp_path / "fsd.index"))
        idx1.add("Article Y", "https://example.com/Y")
        idx1.save()
        idx1.add("Article Z", "https://example.com/Z")  # never saved

        idx2 = FSDIndex(str(tmp_path / "fsd.index"))
        assert idx2.ids == ["https://example.com/Y"]


def test_ids_preserved_after_reload(tmp_path):
    """Article ids keep their insertion order across a reload."""
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx1 = FSDIndex(str(tmp_path / "fsd.index"))
        idx1.add("First article", "https://example.com/1")
        idx1.add("Second article", "https://example.com/2")
        idx1.save()

        idx2 = FSDIndex(str(tmp_path / "fsd.index"))
        assert idx2.ids == ["https://example.com/1", "https://example.com/2"]


def test_load_does_not_embed_anything(tmp_path):
    """Reloading an index from disk never calls the embedding model."""
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx1 = FSDIndex(str(tmp_path / "fsd.index"))
        idx1.add("Article X", "https://example.com/X")
        idx1.save()

    _CALLS.clear()
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        FSDIndex(str(tmp_path / "fsd.index"))
    assert _CALLS.get("embed", 0) == 0


def test_add_same_text_twice_no_crash(fsd):
    """Adding the same text twice must not raise; search finds a duplicate."""
    text = "Ebola outbreak declared in DRC."
    fsd.add(text, "https://example.com/v1")
    fsd.add(text, "https://example.com/v2")
    assert fsd.size == 2
    is_dup, sim, article_id = fsd.query(text)
    assert is_dup is True
    assert sim > 0.99
    # FAISS returns the first hit; with two identical vectors index 0 wins
    assert article_id == "https://example.com/v1"


def test_corrupt_index_starts_fresh(tmp_path):
    """A corrupt index file falls back to an empty index instead of raising."""
    index_path = tmp_path / "test.index"
    index_path.write_bytes(b"not a valid faiss index")
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx = FSDIndex(str(index_path))
    assert idx.size == 0
    assert idx.ids == []


def test_corrupt_sidecar_starts_fresh(tmp_path):
    """A corrupt id sidecar falls back to an empty index instead of raising."""
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx = FSDIndex(str(tmp_path / "fsd.index"))
        idx.add("Article X", "https://example.com/X")
        idx.save()
    (tmp_path / "fsd.index.ids.json").write_text("{not json")

    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx = FSDIndex(str(tmp_path / "fsd.index"))
    assert idx.size == 0
    assert idx.ids == []


def test_index_file_and_sidecar_paths_follow_config(tmp_path):
    """Persistence writes ``<path>`` plus ``<path>.ids.json`` (issue #15 layout)."""
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx = FSDIndex(str(tmp_path / "fsd.index"))
        idx.add("Article X", "https://example.com/X")
        idx.save()

    assert (tmp_path / "fsd.index").exists()
    assert (tmp_path / "fsd.index.ids.json").exists()


# ── Singleton ─────────────────────────────────────────────────────────────────


def test_get_fsd_index_is_a_singleton(tmp_path):
    """The process-wide index is built once and reused."""
    import ebs_llm.novelty.fsd as fsd_module

    with (
        patch.object(fsd_module, "_fsd_index", None),
        patch.object(config, "fsd_index_path", str(tmp_path / "fsd.index")),
        patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed),
    ):
        first = get_fsd_index()
        assert get_fsd_index() is first
        assert first._index_path == tmp_path / "fsd.index"


# ── Numpy vector helpers (labelled L2 normalisation) ─────────────────────────


def test_add_accepts_a_precomputed_normalised_vector(fsd):
    """``add_vector`` accepts an already-normalised embedding."""
    vec = _base_vector("precomputed")
    fsd.add_vector(vec, "https://example.com/vec")
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        is_dup, sim, article_id = fsd.query("precomputed")
    assert is_dup is True
    assert sim == pytest.approx(1.0, abs=1e-5)
    assert article_id == "https://example.com/vec"


def test_add_vector_rejects_wrong_dimension(fsd):
    """A vector of the wrong size is rejected loudly, not silently misindexed."""
    with pytest.raises(ValueError, match="384"):
        fsd.add_vector(np.ones(128, dtype="float32"), "https://example.com/bad")


def test_add_vector_rejects_empty_text(fsd):
    """Adding an empty/blank text is rejected — it would index pure noise."""
    with pytest.raises(ValueError, match="empty"):
        fsd.add("   ", "https://example.com/blank")
