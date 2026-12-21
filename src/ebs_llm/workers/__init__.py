"""Stage workers for the multi-stage queue (ADR-002).

Each worker owns one stage transition and is independently runnable:

    'scraped'   → RelevanceWorker  → 'filtered'
    'filtered'  → ExtractorWorker  → 'extracted'
    'extracted' → NormalizerWorker → 'scored'
    'scored'    → ScorerWorker     → done (terminal)
"""

from .base import BaseWorker
from .extractor import ExtractorWorker
from .normalizer import NormalizerWorker
from .relevance import RelevanceWorker
from .scorer import ScorerWorker

__all__ = [
    "BaseWorker",
    "ExtractorWorker",
    "NormalizerWorker",
    "RelevanceWorker",
    "ScorerWorker",
]
