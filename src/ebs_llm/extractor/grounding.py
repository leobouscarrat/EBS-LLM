"""Grounding check: verify that LLM-extracted fields are spans of the source text.

Prevents hallucinated values (plausible but not mentioned) from propagating
into the KB. Uses substring matching with a normalised text, falling back to
difflib fuzzy matching for paraphrased but still grounded values.
"""

import difflib
import re
import unicodedata


def _normalize(s: str) -> str:
    """Lowercase, strip accents, collapse punctuation/whitespace."""
    s = unicodedata.normalize("NFKD", s.lower())
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def is_grounded(candidate: str, text: str, threshold: float = 0.80) -> bool:
    """Return True if ``candidate`` is (approximately) present in ``text``.

    Strategy:
    1. Exact substring on normalised strings (handles minor punctuation diffs).
    2. Sliding word-window fuzzy match via difflib (handles paraphrasing).

    Args:
        candidate: The LLM-extracted value (disease name or location).
        text: The source text to check against (title + article content).
        threshold: Minimum SequenceMatcher ratio to accept a fuzzy match.

    Returns:
        True if grounded, False if likely hallucinated.
    """
    if not candidate or not candidate.strip():
        return False

    norm_cand = _normalize(candidate)
    if not norm_cand:  # candidate was all punctuation / symbols
        return False
    norm_text = _normalize(text)

    # 1. Exact substring
    if norm_cand in norm_text:
        return True

    # 2. Fuzzy sliding window — window width = candidate word count ± 1
    cand_words = norm_cand.split()
    text_words = norm_text.split()
    w = len(cand_words)

    for i in range(len(text_words)):
        for width in (w, w + 1):
            window = " ".join(text_words[i : i + width])
            if difflib.SequenceMatcher(None, norm_cand, window).ratio() >= threshold:
                return True

    return False
