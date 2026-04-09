"""First Story Detection (FSD): cosine similarity deduplication via FAISS.

Before a new article enters the KB lookup, this module checks whether a
near-identical article has already been processed.  If cosine similarity
to the nearest neighbour exceeds ``config.fsd_threshold``, the article is
flagged as a probable duplicate and its novelty score is capped at 0.05.

Index: FAISS IndexFlatIP on L2-normalised MiniLM-L6-v2 embeddings (384d).
Inner product on unit vectors = cosine similarity.

Persistence: two files next to ``config.fsd_index_path``:
  - ``<path>``          — FAISS binary index
  - ``<path>.urls.json``— parallel list of article URLs (position = vector id)
"""

import json
import logging
from pathlib import Path

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from ..config import config

logger = logging.getLogger(__name__)

_MODEL_NAME = "all-MiniLM-L6-v2"
_DIM = 384

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        logger.info("Loading sentence-transformers model '%s'…", _MODEL_NAME)
        _model = SentenceTransformer(_MODEL_NAME)
    return _model


def _embed(text: str) -> np.ndarray:
    """Return an L2-normalised 384-dim float32 embedding for *text*."""
    vec = _get_model().encode(text, normalize_embeddings=True, convert_to_numpy=True)
    return vec.astype("float32")


class FSDIndex:
    """FAISS-backed cosine similarity index for article-level deduplication.

    Args:
        index_path: Path where the FAISS index file will be persisted.
            A companion ``<index_path>.urls.json`` file is written alongside it.
    """

    def __init__(self, index_path: str) -> None:
        """Initialize the FSD index backed by ``index_path`` on disk."""
        self._index_path = Path(index_path)
        self._urls_path = Path(str(index_path) + ".urls.json")
        self._index: faiss.IndexFlatIP
        self._urls: list[str]
        self._load()

    # ── Persistence ───────────────────────────────────────────────────────────

    def _load(self) -> None:
        """Load index + URL list from disk, or initialise an empty index."""
        if self._index_path.exists() and self._urls_path.exists():
            try:
                self._index = faiss.read_index(str(self._index_path))
                self._urls = json.loads(self._urls_path.read_text())
                logger.debug("FSD index loaded: %d vectors.", self._index.ntotal)
                return
            except Exception as exc:
                logger.warning("Could not load FSD index (%s) — starting fresh.", exc)
        self._index = faiss.IndexFlatIP(_DIM)
        self._urls = []

    def _save(self) -> None:
        self._index_path.parent.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._index, str(self._index_path))
        self._urls_path.write_text(json.dumps(self._urls))

    def save(self) -> None:
        """Persist the index to disk (public API for batch writes).

        Call this once after processing a batch of articles, instead of
        persisting after every single ``add()`` call.
        """
        self._save()

    # ── Public API ────────────────────────────────────────────────────────────

    def search(self, text: str, threshold: float) -> tuple[bool, float, str | None]:
        """Check whether *text* is a near-duplicate of any indexed article.

        Args:
            text: Article text to check (typically title + first 3 000 chars).
            threshold: Minimum cosine similarity to declare a duplicate.

        Returns:
            A 3-tuple ``(is_duplicate, cosine_sim, nearest_url)``.
            If the index is empty, returns ``(False, 0.0, None)``.
            ``nearest_url`` is ``None`` only when the index is empty.
        """
        if self._index.ntotal == 0:
            return False, 0.0, None

        vec = _embed(text).reshape(1, -1)
        distances, indices = self._index.search(vec, 1)
        sim = float(distances[0][0])
        idx = int(indices[0][0])
        nearest_url = self._urls[idx] if idx >= 0 else None
        return sim >= threshold, sim, nearest_url

    def add(self, text: str, url: str) -> None:
        """Embed *text* and add it to the index under *url*.

        Note: does NOT auto-persist. Call ``save()`` once after the batch.

        Args:
            text: Article text to embed and index.
            url: URL of the article (used for reporting near-duplicates).
        """
        vec = _embed(text).reshape(1, -1)
        self._index.add(vec)
        self._urls.append(url)
        logger.debug("FSD index updated: %d vectors total.", self._index.ntotal)


# ── Module-level singleton ────────────────────────────────────────────────────

_fsd_index: FSDIndex | None = None


def get_fsd_index() -> FSDIndex:
    """Return the process-wide FSD index, loading it from disk on first call."""
    global _fsd_index
    if _fsd_index is None:
        _fsd_index = FSDIndex(config.fsd_index_path)
    return _fsd_index
