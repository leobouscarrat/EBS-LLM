"""Tests for the FSD (First Story Detection) deduplication module."""

import numpy as np
import pytest
from unittest.mock import patch

from ebs_llm.novelty.fsd import FSDIndex


def _fake_embed(text: str) -> np.ndarray:
    """Deterministic unit vector seeded on text hash — no model download needed."""
    rng = np.random.default_rng(abs(hash(text)) % (2**32))
    vec = rng.standard_normal(384).astype("float32")
    vec /= np.linalg.norm(vec)
    return vec


@pytest.fixture
def fsd(tmp_path):
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        yield FSDIndex(str(tmp_path / "test.index"))


# ── Empty index ───────────────────────────────────────────────────────────────


def test_empty_index_not_duplicate(fsd):
    is_dup, sim, url = fsd.search("any article text", threshold=0.85)
    assert is_dup is False
    assert sim == 0.0
    assert url is None


# ── Exact duplicate ───────────────────────────────────────────────────────────


def test_identical_article_is_duplicate(fsd):
    text = "Nipah virus outbreak confirmed in Bangladesh — 10 cases."
    fsd.add(text, "https://who.int/article1")
    is_dup, sim, url = fsd.search(text, threshold=0.85)
    assert is_dup is True
    assert sim > 0.99
    assert url == "https://who.int/article1"


def test_identical_article_returns_correct_url(fsd):
    fsd.add("Article A text", "https://who.int/A")
    fsd.add("Article B text", "https://who.int/B")
    is_dup, sim, url = fsd.search("Article A text", threshold=0.85)
    assert is_dup is True
    assert url == "https://who.int/A"


# ── Different article ─────────────────────────────────────────────────────────


def test_different_article_not_duplicate(fsd):
    fsd.add("Nipah virus outbreak in Bangladesh.", "https://who.int/article1")
    # Random unit vectors in 384d are nearly orthogonal — cosine ≈ 0
    is_dup, sim, _ = fsd.search("Cholera rising in South Sudan.", threshold=0.85)
    assert is_dup is False
    assert sim < 0.85


# ── Threshold boundary ────────────────────────────────────────────────────────


def test_same_text_high_threshold(fsd):
    text = "Some article text"
    fsd.add(text, "https://example.com/1")
    # Same text → cosine ≈ 1.0 (float32 rounding may give 0.9999...); a high but
    # sub-1 threshold still catches it as a duplicate.
    is_dup, sim, _ = fsd.search(text, threshold=0.99)
    assert is_dup is True
    assert sim > 0.99


def test_threshold_above_one_never_duplicate(fsd):
    text = "Some article text"
    fsd.add(text, "https://example.com/1")
    # threshold > 1.0 can never be met (cosine ∈ [-1, 1])
    is_dup, _, _ = fsd.search(text, threshold=1.01)
    assert is_dup is False


# ── Persistence ───────────────────────────────────────────────────────────────


def test_index_persists_across_instances(tmp_path):
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx1 = FSDIndex(str(tmp_path / "test.index"))
        idx1.add("Article X", "https://example.com/X")
        idx1.save()
        assert idx1._index.ntotal == 1

        idx2 = FSDIndex(str(tmp_path / "test.index"))
        assert idx2._index.ntotal == 1
        assert idx2._urls == ["https://example.com/X"]


def test_urls_preserved_after_reload(tmp_path):
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx1 = FSDIndex(str(tmp_path / "test.index"))
        idx1.add("First article", "https://example.com/1")
        idx1.add("Second article", "https://example.com/2")
        idx1.save()

        idx2 = FSDIndex(str(tmp_path / "test.index"))
        assert idx2._urls == ["https://example.com/1", "https://example.com/2"]


def test_add_same_text_twice_no_crash(fsd):
    """Adding the same text twice must not raise; search still finds a duplicate."""
    text = "Ebola outbreak declared in DRC."
    fsd.add(text, "https://example.com/v1")
    fsd.add(text, "https://example.com/v2")  # second add — same vector
    assert fsd._index.ntotal == 2
    is_dup, sim, url = fsd.search(text, threshold=0.85)
    assert is_dup is True
    assert sim > 0.99
    # FAISS returns the first hit; with two identical vectors index 0 wins
    assert url == "https://example.com/v1"


def test_corrupt_index_starts_fresh(tmp_path):
    index_path = tmp_path / "test.index"
    index_path.write_bytes(b"not a valid faiss index")
    with patch("ebs_llm.novelty.fsd._embed", side_effect=_fake_embed):
        idx = FSDIndex(str(index_path))
    # Should fall back to empty index without raising
    assert idx._index.ntotal == 0
    assert idx._urls == []