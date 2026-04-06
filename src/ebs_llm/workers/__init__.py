"""Multi-stage pipeline workers (ADR-002).

Each worker reads from one queue stage, processes a payload, and writes
to the next stage (or persists to the database for the terminal stage).
"""

from .extractor import ExtractorWorker
from .normalizer import NormalizerWorker
from .relevance import RelevanceWorker
from .scorer import ScorerWorker

__all__ = [
    "ExtractorWorker",
    "NormalizerWorker",
    "RelevanceWorker",
    "ScorerWorker",
]
