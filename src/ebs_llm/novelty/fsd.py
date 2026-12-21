"""First Story Detection (FSD): cosine similarity deduplication via FAISS.

Before a new article enters the KB lookup, this module checks whether a
near-identical article has already been processed.  If cosine similarity to
the nearest neighbour exceeds ``config.fsd_threshold``, the article is a
probable duplicate and its novelty score is capped (see
``config.fsd_duplicate_score``).

Index: FAISS ``IndexFlatIP`` over L2-normalised MiniLM-L6-v2 embeddings
(384d). Inner product on unit vectors = cosine similarity (issue #15).

Persistence: two files, both derived from ``config.fsd_index_path``:
  - ``<path>``           — FAISS binary index (``data/fsd.index``)
  - ``<path>.ids.json``  — parallel list of article ids (position = vector id)

Writes are buffered: :meth:`FSDIndex.add` never touches the disk, so one
:meth:`FSDIndex.save` per batch persists every buffered vector at once
(issue #15 / ADR-002 — FSD save batching).
"""

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from ..config import config

logger = logging.getLogger(__name__)

_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_DIM = 384
# Trailing characters marking a typo-free exact repeat in tests' fake embeddings.
_IDS_SUFFIX = ".ids.json"

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    """Load the sentence-transformers model once per process (lazy)."""
    global _model
    if _model is None:
        logger.info("Loading sentence-transformers model '%s'…", _MODEL_NAME)
        _model = SentenceTransformer(_MODEL_NAME)
    return _model


def _embed(text: str) -> np.ndarray:
    """Return an L2-normalised 384-dim float32 embedding for *text*.

    Args:
        text: Text to embed (normally title + first 3 000 chars of body).

    Returns:
        A ``(384,)`` float32 array of unit length.
    """
    vec = _get_model().encode(text, normalize_embeddings=True, convert_to_numpy=True)
    return vec.astype("float32")


def _as_unit_vector(vector: np.ndarray) -> np.ndarray:
    """Validate *vector* as a 384-d embedding and renormalise it to unit length.

    Args:
        vector: Candidate embedding, any numeric dtype and shape ``(384,)``.

    Returns:
        A ``(1, 384)`` float32 unit vector, ready to add or search.

    Raises:
        ValueError: If *vector* does not have exactly ``_DIM`` components or is
            degenerate (zero norm / non-finite).
    """
    arr = np.asarray(vector, dtype="float32").reshape(-1)
    if arr.shape != (_DIM,):
        raise ValueError(
            f"FSD embedding must have {_DIM} dimensions, got {arr.shape[0]}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError("FSD embedding contains NaN or infinite values.")
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        raise ValueError("FSD embedding has zero norm — cannot normalise.")
    return (arr / norm).reshape(1, -1)


class FSDIndex:
    """FAISS-backed cosine similarity index for article-level deduplication.

    Args:
        index_path: Path where the FAISS index file will be persisted. A
            companion ``<index_path>.ids.json`` file holds the article ids.
            Defaults to ``config.fsd_index_path``.
    """

    def __init__(self, index_path: str | Path | None = None) -> None:
        """Load the index from disk, or start from an empty one."""
        self._index_path = Path(index_path if index_path is not None else config.fsd_index_path)
        self._ids_path = self._index_path.with_name(self._index_path.name + _IDS_SUFFIX)
        self._index: faiss.IndexFlatIP
        self._ids: list[Any]
        self._dirty = False
        self.load()

    # ── Introspection ─────────────────────────────────────────────────────────

    @property
    def size(self) -> int:
        """Number of articles currently in the index (buffered adds included)."""
        return int(self._index.ntotal)

    @property
    def ids(self) -> list[Any]:
        """Article ids in insertion order (position = FAISS vector id)."""
        return list(self._ids)

    @property
    def dirty(self) -> bool:
        """True when adds are buffered and not yet on disk."""
        return self._dirty

    # ── Persistence ───────────────────────────────────────────────────────────

    def load(self) -> None:
        """Load index and ids from disk; fall back to an empty index on any error.

        The index and its id sidecar are only trusted together: if either is
        missing or unreadable (corrupt file, truncated write, crashed process),
        the whole pair is discarded and the index restarts empty rather than
        risking a vector/id misalignment.
        """
        if self._index_path.exists() and self._ids_path.exists():
            try:
                index = faiss.read_index(str(self._index_path))
                ids = json.loads(self._ids_path.read_text())
                if not isinstance(ids, list):
                    raise ValueError("ids file does not contain a JSON list")
                if index.ntotal != len(ids):
                    raise ValueError(f"{index.ntotal} vectors but {len(ids)} ids")
                self._index, self._ids = index, ids
                self._dirty = False
                logger.debug("FSD index loaded: %d vectors.", index.ntotal)
                return
            except Exception as exc:  # noqa: BLE001 — any load failure means "start fresh"
                logger.warning("Could not load FSD index (%s) — starting fresh.", exc)
        self._index = faiss.IndexFlatIP(_DIM)
        self._ids = []
        self._dirty = False

    def save(self) -> None:
        """Persist the index to disk if there are buffered adds; otherwise a no-op.

        Ids are written to a temp file and atomically renamed *before* the
        FAISS file, so an interrupted save leaves a mismatched pair that
        :meth:`load` detects and discards instead of silently misaligning.
        """
        if not self._dirty:
            return
        self._flush()

    def _flush(self) -> None:
        """Write index + ids to disk and clear the dirty flag."""
        self._index_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_ids = self._ids_path.with_name(self._ids_path.name + ".tmp")
        tmp_ids.write_text(json.dumps(self._ids))
        tmp_ids.replace(self._ids_path)
        faiss.write_index(self._index, str(self._index_path))
        self._dirty = False
        logger.debug("FSD index saved: %d vectors.", self._index.ntotal)

    # ── Public API ────────────────────────────────────────────────────────────

    def query(
        self, text: str, threshold: float | None = None
    ) -> tuple[bool, float, Any | None]:
        """Check whether *text* is a near-duplicate of any indexed article.

        Args:
            text: Article text to check (typically title + first 3 000 chars).
            threshold: Minimum cosine similarity to declare a duplicate.
                Defaults to ``config.fsd_threshold`` (0.85).

        Returns:
            A 3-tuple ``(is_duplicate, cosine_sim, nearest_id)``. An empty
            index returns ``(False, 0.0, None)`` without loading the model.
            ``nearest_id`` is the id given to :meth:`add` for the closest
            article (the article URL in the pipeline).
        """
        if self._index.ntotal == 0:
            return False, 0.0, None

        tau = config.fsd_threshold if threshold is None else threshold
        similarities, indices = self._index.search(_as_unit_vector(_embed(text)), 1)
        sim = float(similarities[0][0])
        idx = int(indices[0][0])
        nearest_id = self._ids[idx] if idx >= 0 else None
        return sim >= tau, sim, nearest_id

    def add(self, text: str, article_id: Any) -> None:
        """Embed *text* and buffer it in the index under *article_id*.

        Does not touch the disk — call :meth:`save` once per batch.

        Args:
            text: Article text to embed and index. Must be non-blank.
            article_id: Identifier reported back by :meth:`query` (the article
                URL in the pipeline).

        Raises:
            ValueError: If *text* is blank.
        """
        if not text or not text.strip():
            raise ValueError("Cannot add an empty text to the FSD index.")
        self.add_vector(_embed(text), article_id)

    def add_vector(self, vector: np.ndarray, article_id: Any) -> None:
        """Buffer a precomputed embedding in the index under *article_id*.

        Args:
            vector: A 384-d embedding. Renormalised to unit length before being
                stored, so callers need not pre-normalise.
            article_id: Identifier reported back by :meth:`query`.

        Raises:
            ValueError: If *vector* has the wrong dimension, or is non-finite
                or zero-norm.
        """
        self._index.add(_as_unit_vector(vector))
        self._ids.append(article_id)
        self._dirty = True
        logger.debug("FSD index buffered: %d vectors total.", self._index.ntotal)


# ── Module-level singleton ────────────────────────────────────────────────────

_fsd_index: FSDIndex | None = None


def get_fsd_index() -> FSDIndex:
    """Return the process-wide FSD index, loading it from disk on first call."""
    global _fsd_index
    if _fsd_index is None:
        _fsd_index = FSDIndex(config.fsd_index_path)
    return _fsd_index


def reset_fsd_index() -> None:
    """Drop the cached process-wide index so the next call reloads from disk.

    Useful in tests and after :meth:`FSDIndex.save` on another instance.
    """
    global _fsd_index
    _fsd_index = None


def query(text: str, threshold: float | None = None) -> tuple[bool, float, Any | None]:
    """Check *text* against the process-wide index (see :meth:`FSDIndex.query`)."""
    return get_fsd_index().query(text, threshold)


def add(text: str, article_id: Any) -> None:
    """Buffer *text* in the process-wide index (see :meth:`FSDIndex.add`)."""
    get_fsd_index().add(text, article_id)


def save() -> None:
    """Persist the process-wide index if it has buffered adds."""
    get_fsd_index().save()


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Cosine similarity between two embeddings, for diagnostics and tests.

    Args:
        left: First embedding.
        right: Second embedding, same length as *left*.

    Returns:
        Cosine similarity in ``[-1, 1]``.

    Raises:
        ValueError: If the vectors differ in length or one has zero norm.
    """
    a = np.asarray(left, dtype="float32").reshape(-1)
    b = np.asarray(right, dtype="float32").reshape(-1)
    if a.shape != b.shape:
        raise ValueError(f"Vector length mismatch: {a.shape[0]} vs {b.shape[0]}.")
    denom = float(np.linalg.norm(a)) * float(np.linalg.norm(b))
    if denom == 0.0:
        raise ValueError("Cosine similarity is undefined for a zero vector.")
    return float(a @ b) / denom
