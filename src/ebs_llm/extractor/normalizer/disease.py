"""Disease name normalizer using the Human Disease Ontology (DOID).

Loads doid.obo from the OBO Foundry on first use and caches it locally.
Maps disease names and synonyms (English) to DOID identifiers.
"""

import logging
import re
import urllib.request
from pathlib import Path

import obonet

logger = logging.getLogger(__name__)

_DOID_URL = "https://purl.obolibrary.org/obo/doid.obo"
_CACHE_PATH = Path("data/doid.obo")

# Manual overrides for common WHO DON names not well covered by DOID synonyms.
# All IDs verified against https://disease-ontology.org/
_OVERRIDES: dict[str, str] = {
    "mpox": "DOID:13250",
    "monkeypox": "DOID:13250",
    "covid-19": "DOID:0080600",
    "covid19": "DOID:0080600",
    "sars-cov-2": "DOID:0080600",
    "avian influenza": "DOID:4492",
    "bird flu": "DOID:4492",
    "h5n1": "DOID:4492",
    "mers": "DOID:0080642",
    "mers-cov": "DOID:0080642",
    "middle east respiratory syndrome": "DOID:0080642",
    "nipah": "DOID:0050175",
    "nipah virus infection": "DOID:0050175",
    "marburg": "DOID:0050082",
    "marburg virus disease": "DOID:0050082",
    "ebola": "DOID:4325",
    "ebola virus disease": "DOID:4325",
    "lassa fever": "DOID:11108",
    "rift valley fever": "DOID:1328",
    "yellow fever": "DOID:9682",
    "dengue": "DOID:12205",
    "dengue fever": "DOID:12205",
    "cholera": "DOID:1498",
    "plague": "DOID:11101",
    "zika": "DOID:0060478",
    "zika virus disease": "DOID:0060478",
    "chikungunya": "DOID:0050012",
    "anthrax": "DOID:7427",
    "meningococcal disease": "DOID:3953",
    "leptospirosis": "DOID:2307",
    "hepatitis e": "DOID:4411",
    "diphtheria": "DOID:11405",
    "botulism": "DOID:11976",
}


def _load_lookup(cache_path: Path = _CACHE_PATH) -> dict[str, str]:
    """Load DOID → name/synonym lookup dict, downloading OBO if needed.

    Returns an empty dict (and logs a warning) if the OBO file cannot be
    downloaded or parsed — the pipeline degrades gracefully with overrides only.
    """
    if not cache_path.exists():
        logger.info("Downloading doid.obo to %s …", cache_path)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(_DOID_URL, cache_path)  # noqa: S310
        except Exception as exc:
            logger.warning(
                "Failed to download doid.obo: %s — OBO lookup disabled, overrides only.", exc
            )
            return {}

    logger.info("Loading DOID from %s …", cache_path)
    try:
        graph = obonet.read_obo(str(cache_path))
    except Exception as exc:
        logger.warning("Failed to parse doid.obo: %s — OBO lookup disabled, overrides only.", exc)
        cache_path.unlink(missing_ok=True)  # allow re-download on next run
        return {}

    lookup: dict[str, str] = {}
    syn_re = re.compile(r'"([^"]+)"')

    for node, data in graph.nodes(data=True):
        name = data.get("name", "")
        if name:
            lookup[name.lower()] = node
        for syn_entry in data.get("synonym", []):
            m = syn_re.search(syn_entry)
            if m:
                lookup[m.group(1).lower()] = node

    return lookup


# Module-level cache — loaded once per process
_lookup: dict[str, str] | None = None


def _get_lookup() -> dict[str, str]:
    global _lookup
    if _lookup is None:
        _lookup = _load_lookup()
    return _lookup


def normalize_disease(name: str) -> tuple[str | None, bool]:
    """Map a disease name to a DOID identifier.

    Args:
        name: Raw disease name as extracted by the LLM.

    Returns:
        Tuple of (disease_id, normalized) where disease_id is the DOID string
        (e.g. "DOID:12205") or None if no match found, and normalized is True
        when a canonical ID was resolved.
    """
    key = name.strip().lower()

    # 1. Manual overrides take priority
    if key in _OVERRIDES:
        return _OVERRIDES[key], True

    lookup = _get_lookup()

    # 2. Exact match
    if key in lookup:
        return lookup[key], True

    # 3. Substring match — name is contained in a known label
    for label, doid in lookup.items():
        if key in label or label in key:
            return doid, True

    return None, False
