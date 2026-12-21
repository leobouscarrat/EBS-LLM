"""Disease name normalizer — multilingual lookup (V2a).

Resolution order, cheapest and most authoritative first:

1. **Manual overrides** (`_OVERRIDES`) — curated English *and* multilingual names
   for WHO DON terms the machine sources get wrong or miss entirely.
2. **Multilingual index, same language** — Wikidata items carrying property
   P699 (Disease Ontology ID), keyed by label in the detected language.
3. **Multilingual index, any language** — same index, language-agnostic.
4. **DOID OBO exact match** — authoritative English names and synonyms.
5. **DOID OBO substring match** — last resort, see `_substring_match`.

Both machine sources degrade gracefully to an empty mapping, so the normalizer
never raises because of a missing file or a dead endpoint; the pipeline keeps
running on overrides alone.

Sources
-------
* ``data/doid.obo`` — Human Disease Ontology (OBO Foundry), English names +
  synonyms. Downloaded on first use, ~7 MB.
* Wikidata P699 — multilingual disease labels. This replaces the Hugging Face
  datasets named in issue #14 (``euranova/orphanet_translation``,
  ``euranova/wikidata_property_extraction``): those are *code* repositories
  (SPARQL extractors), not datasets, and do not exist on the Hub. P699 gives
  the same label→DOID mapping directly from Wikidata.

Wikidata is queried through the QLever mirror, which answers the full bulk
per-language export in well under a second and needs no key. The result is
cached in ``data/disease_multilingual.json``.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
import urllib.request
from collections.abc import Callable
from pathlib import Path

import obonet

logger = logging.getLogger(__name__)

_DOID_URL = "https://purl.obolibrary.org/obo/doid.obo"
_CACHE_PATH = Path("data/doid.obo")

_WIKIDATA_ENDPOINT = "https://qlever.dev/api/wikidata"
_USER_AGENT = "EBS-LLM/0.3 (disease normalisation; https://github.com/leobouscarrat/EBS-LLM)"
_MULTILINGUAL_CACHE_PATH = Path("data/disease_multilingual.json")

#: Languages pulled from Wikidata. Covers WHO DON's working languages.
LANGUAGES: tuple[str, ...] = ("en", "fr", "es", "ar")

_LANG_NAMES = {
    "en": "English",
    "fr": "French",
    "es": "Spanish",
    "ar": "Arabic",
}

_SPARQL_TEMPLATE = (
    "PREFIX wdt: <http://www.wikidata.org/prop/direct/> "
    "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> "
    "PREFIX skos: <http://www.w3.org/2004/02/skos/core#> "
    'SELECT ?code ?lab WHERE {{ {pattern} FILTER(LANG(?lab) = "{lang}") }}'
)

# Every label paired with its DOID code; exact-match keys only.
_PATTERN_LABEL = "?e wdt:P699 ?code ; rdfs:label ?lab ."

_DOID_CODE_RE = re.compile(r"^DOID:\d+$")

# ── Manual overrides ─────────────────────────────────────────────────────────
# English names plus multilingual forms for WHO DON terms. Every ID is verified
# against doid.obo; rows that look redundant are kept so a future OBO release
# that renames or drops them cannot silently break the pipeline. The
# `check_doid_overrides.py` script re-verifies all of this on demand.
_OVERRIDES: dict[str, str] = {
    # ── Respiratory / emerging respiratory ──
    "mpox": "DOID:3292",
    "monkeypox": "DOID:3292",
    "variole du singe": "DOID:3292",
    "viruela del mono": "DOID:3292",
    "covid-19": "DOID:0080600",
    "covid19": "DOID:0080600",
    "sars-cov-2": "DOID:0080600",
    "covid": "DOID:0080600",
    "avian influenza": "DOID:4492",
    "bird flu": "DOID:4492",
    "avian flu": "DOID:4492",
    "h5n1": "DOID:4492",
    "h5n1 avian influenza": "DOID:4492",
    "influenza aviaire": "DOID:4492",
    "grippe aviaire": "DOID:4492",
    "gripe aviaria": "DOID:4492",
    "إنفلونزا الطيور": "DOID:4492",
    "mers": "DOID:0080642",
    "mers-cov": "DOID:0080642",
    "middle east respiratory syndrome": "DOID:0080642",
    # ── Viral haemorrhagic fevers ──
    "nipah": "DOID:0050192",
    "nipah virus": "DOID:0050192",
    "nipah virus infection": "DOID:0050192",
    "nipah virus encephalitis": "DOID:0050192",
    "marburg": "DOID:4327",
    "marburg virus disease": "DOID:4327",
    "marburg haemorrhagic fever": "DOID:4327",
    "marburg hemorrhagic fever": "DOID:4327",
    "ebola": "DOID:4325",
    "ebola virus disease": "DOID:4325",
    "ebola hemorrhagic fever": "DOID:4325",
    "ébola": "DOID:4325",
    "ebolavirus disease": "DOID:4325",
    "fièvre hémorragique ebola": "DOID:4325",
    "fièvre hémorragique à virus ebola": "DOID:4325",
    "fiebre hemorrágica del ébola": "DOID:4325",
    "lassa fever": "DOID:9537",
    "lassa": "DOID:9537",
    "fièvre de lassa": "DOID:9537",
    "fiebre de lassa": "DOID:9537",
    "rift valley fever": "DOID:1328",
    "fièvre de la vallée du rift": "DOID:1328",
    "yellow fever": "DOID:9682",
    "fièvre jaune": "DOID:9682",
    "fiebre amarilla": "DOID:9682",
    "dengue": "DOID:12205",
    "dengue fever": "DOID:12205",
    "dengue disease": "DOID:12205",
    "fièvre dengue": "DOID:12205",
    "حمى الضنك": "DOID:12205",
    "zika": "DOID:0060478",
    "zika virus disease": "DOID:0060478",
    "zika fever": "DOID:0060478",
    "virus zika": "DOID:0060478",
    "chikungunya": "DOID:0050012",
    "chikungunya fever": "DOID:0050012",
    # ── Bacterial / zoonotic ──
    "cholera": "DOID:1498",
    "choléra": "DOID:1498",
    "cólera": "DOID:1498",
    "الكوليرا": "DOID:1498",
    "plague": "DOID:3482",
    "bubonic plague": "DOID:10773",
    "pneumonic plague": "DOID:10398",
    "peste": "DOID:3482",
    "peste bubonique": "DOID:10773",
    "peste bubónica": "DOID:3482",
    "الطاعون": "DOID:3482",
    "طاعون": "DOID:3482",
    "anthrax": "DOID:7427",
    "anthrax disease": "DOID:7427",
    "maladie du charbon": "DOID:7427",
    "carbunco": "DOID:7427",
    "الجمرة الخبيثة": "DOID:7427",
    "meningococcal disease": "DOID:0080176",
    "meningococcal meningitis": "DOID:0080176",
    "méningococcie": "DOID:0080176",
    "leptospirosis": "DOID:2297",
    "leptospirose": "DOID:2297",
    "hepatitis e": "DOID:4411",
    "hépatite e": "DOID:4411",
    "diphtheria": "DOID:11405",
    "diphtérie": "DOID:11405",
    "difteria": "DOID:11405",
    "botulism": "DOID:11976",
    "botulisme": "DOID:11976",
    "botulismo": "DOID:11976",
    # ── Vaccine-preventable (absent or mislabelled in Wikidata's P699) ──
    "measles": "DOID:8622",
    "rougeole": "DOID:8622",
    "sarampión": "DOID:8622",
    "rubeola": "DOID:8622",
    "الحصبة": "DOID:8622",
}


def _normalize_override_keys() -> dict[str, str]:
    """Re-key `_OVERRIDES` on `normalize_key` so lookups are form-insensitive.

    Done at import so both accented (`choléra`) and unaccented (`cholera`)
    keys are reachable from the accent-folded lookup path.
    """
    out: dict[str, str] = {}
    for raw, doid in _OVERRIDES.items():
        out[normalize_key(raw)] = doid
    return out


# ── Text normalisation ───────────────────────────────────────────────────────


def normalize_key(name: str, *, fold_accents: bool = False) -> str:
    """Normalize a disease name for use as a lookup key.

    Lowercases, treats dashes as spaces, collapses whitespace.

    Args:
        name: Raw disease name.
        fold_accents: Also strip combining marks, so ``"Choléra"`` and
            ``"Cholera"`` collapse to the same key.

    Returns:
        The normalized key.
    """
    key = name.strip().lower().replace("—", " ").replace("–", " ").replace("-", " ")
    if fold_accents:
        key = "".join(c for c in unicodedata.normalize("NFD", key) if not unicodedata.combining(c))
    return " ".join(key.split())


_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_SPANISH_MARKERS = ("ñ", "ó", "í", "á", "ú", "¿", "¡")
_FRENCH_MARKERS = ("è", "ê", "ç", "œ", "à", "û", "î", "â", "ô", "ë", "ï")
#: Unaccented tokens that only occur in one of the languages we index. Kept
#: deliberately small and unambiguous — guessing wrong here is worse than
#: falling through to the language-agnostic pass.
_FRENCH_TOKENS = frozenset({"grippe", "rougeole", "peste", "charbon", "diphtérie", "choléra"})
_SPANISH_TOKENS = frozenset({"sarampión", "fiebre", "difteria", "carbunco", "ébola"})


def detect_language(name: str) -> str:
    """Best-effort language guess for a disease name.

    Script, diacritic and small vocabulary heuristics only — enough to break
    ties between languages in the multilingual index. Unknown names fall back
    to ``"en"``.

    Args:
        name: Raw disease name.

    Returns:
        One of the keys in `LANGUAGES`.
    """
    if _ARABIC_RE.search(name):
        return "ar"
    low = name.lower()
    tokens = set(normalize_key(low).split())
    if any(m in low for m in _SPANISH_MARKERS) and not any(m in low for m in _FRENCH_MARKERS):
        return "es"
    if any(m in low for m in _FRENCH_MARKERS):
        return "fr"
    if tokens & _FRENCH_TOKENS:
        return "fr"
    if tokens & _SPANISH_TOKENS:
        return "es"
    # `é` alone is ambiguous (ébola is Spanish, choléra is French); leave it to
    # the "any language" pass rather than guessing wrong here.
    return "en"


def guess_language(name: str, explicit: str | None = None) -> str:
    """Return the caller-supplied language when given, else `detect_language`.

    Args:
        name: Raw disease name.
        explicit: Language code supplied by the caller, if any.

    Returns:
        A language code from `LANGUAGES`.
    """
    if explicit:
        return explicit
    return detect_language(name)


# ── Wikidata multilingual index ──────────────────────────────────────────────


def _http_sparql(query: str, timeout: float = 120.0) -> dict | None:
    """POST a SPARQL query to QLever and return the parsed JSON payload.

    Args:
        query: SPARQL query text.
        timeout: Request timeout in seconds.

    Returns:
        Parsed JSON, or ``None`` on any transport/HTTP error.
    """
    body = query.encode("utf-8")
    request = urllib.request.Request(  # noqa: S310
        _WIKIDATA_ENDPOINT,
        data=body,
        headers={
            "Content-Type": "application/sparql-query",
            "Accept": "application/sparql-results+json",
            "User-Agent": _USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            if response.status != 200:
                logger.warning("Wikidata SPARQL returned HTTP %s", response.status)
                return None
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 — never fail the pipeline on a lookup
        logger.warning("Wikidata SPARQL request failed: %s", exc)
        return None


def _fetch_lang(lang: str) -> dict | None:
    """Fetch every P699 label in one language."""
    return _http_sparql(_SPARQL_TEMPLATE.format(pattern=_PATTERN_LABEL, lang=lang))


def collect_wikidata_labels(
    fetch: Callable[[str], dict | None] | None = None,
    languages: tuple[str, ...] = LANGUAGES,
) -> dict[tuple[str, str], str]:
    """Build a ``{(name, lang): DOID}`` map from Wikidata P699 labels.

    Args:
        fetch: Callable taking a language code and returning a SPARQL-JSON
            payload (or ``None`` on failure). Defaults to the live endpoint.
        languages: Language codes to pull.

    Returns:
        Mapping keyed by ``(normalize_key(label), lang)``. Empty when every
        language fails.
    """
    fetch = fetch or _fetch_lang
    entries: dict[tuple[str, str], str] = {}

    for lang in languages:
        payload = fetch(lang)
        if not payload:
            logger.warning("No Wikidata labels for %s (%s) — skipping", lang, _LANG_NAMES.get(lang))
            continue
        try:
            bindings = payload["results"]["bindings"]
        except (KeyError, TypeError):
            logger.warning("Unexpected SPARQL payload for %s — skipping", lang)
            continue

        count = 0
        for row in bindings:
            try:
                code = row["code"]["value"]
                label = row["lab"]["value"]
            except (KeyError, TypeError):
                continue
            if not _DOID_CODE_RE.match(code) or not label.strip():
                continue
            entries[(normalize_key(label), lang)] = code
            count += 1
        logger.info("Wikidata %s: %d labels", lang, count)

    return entries


def _read_multilingual_cache(path: Path) -> dict[tuple[str, str], str]:
    """Read the on-disk cache; return ``{}`` when absent or corrupt."""
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Ignoring unreadable multilingual cache %s: %s", path, exc)
        return {}

    entries: dict[tuple[str, str], str] = {}
    if not isinstance(raw, dict):
        return {}
    for lang, names in raw.items():
        if not isinstance(names, dict):
            continue
        for name, code in names.items():
            if isinstance(code, str) and _DOID_CODE_RE.match(code):
                entries[(name, lang)] = code
    return entries


def _write_multilingual_cache(entries: dict[tuple[str, str], str], path: Path) -> None:
    """Persist the index as ``{lang: {name: DOID}}``. Best-effort."""
    nested: dict[str, dict[str, str]] = {}
    for (name, lang), code in entries.items():
        nested.setdefault(lang, {})[name] = code
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(nested, ensure_ascii=False, indent=0), encoding="utf-8")
        logger.info("Wrote multilingual disease cache to %s", path)
    except OSError as exc:
        logger.warning("Could not write multilingual cache %s: %s", path, exc)


def load_multilingual_index(
    fetch: Callable[[str], dict | None] | None = None,
    languages: tuple[str, ...] = LANGUAGES,
    refresh: bool = False,
) -> dict[tuple[str, str], str]:
    """Load the multilingual ``{(name, lang): DOID}`` index, using a disk cache.

    Args:
        fetch: SPARQL fetcher (see `collect_wikidata_labels`). Only called
            when the cache is missing, empty, or `refresh` is set.
        languages: Language codes to pull when fetching.
        refresh: Force a network fetch, ignoring any existing cache.

    Returns:
        The index. Empty when the cache is absent and fetching fails, which
        leaves the normalizer working from DOID OBO plus overrides.
    """
    if not refresh:
        cached = _read_multilingual_cache(_MULTILINGUAL_CACHE_PATH)
        if cached:
            logger.info("Loaded %d multilingual labels from cache", len(cached))
            return cached

    entries = collect_wikidata_labels(fetch=fetch, languages=languages)
    if entries:
        _write_multilingual_cache(entries, _MULTILINGUAL_CACHE_PATH)
    else:
        logger.warning(
            "Multilingual index unavailable — falling back to DOID OBO + overrides only."
        )
    return entries


# ── DOID OBO English lookup ──────────────────────────────────────────────────


def _load_lookup(cache_path: Path = _CACHE_PATH) -> dict[str, str]:
    """Load the DOID name/synonym lookup, downloading the OBO if needed.

    Args:
        cache_path: Where to cache ``doid.obo``.

    Returns:
        Mapping of ``{lowercased name or synonym: DOID}``. Empty (with a
        logged warning) if the file cannot be downloaded or parsed.
    """
    if not cache_path.exists():
        logger.info("Downloading doid.obo to %s …", cache_path)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(_DOID_URL, cache_path)  # noqa: S310
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Failed to download doid.obo: %s — OBO lookup disabled, overrides only.", exc
            )
            return {}

    logger.info("Loading DOID from %s …", cache_path)
    try:
        graph = obonet.read_obo(str(cache_path))
    except Exception as exc:  # noqa: BLE001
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


def _substring_match(key: str, lookup: dict[str, str]) -> tuple[str | None, bool]:
    """Match ``key`` against OBO labels by substring, preferring close matches.

    A bare substring scan is order-dependent, so ``"plague"`` could return
    *pneumonic plague* before *plague*. Candidates are therefore ranked:
    exact-length labels first, then the shortest label, then the shortest
    extra text. That makes ``"plague"`` land on *plague* and ``"nipah"`` on
    *Nipah virus encephalitis* rather than an unrelated neighbour.

    Args:
        key: Normalized disease name.
        lookup: DOID OBO lookup dict.

    Returns:
        ``(doid, True)`` on a match, else ``(None, False)``.
    """
    candidates: list[tuple[int, int, str]] = []  # (is_exact_length, label_len, doid)
    for label, doid in lookup.items():
        if key in label or label in key:
            candidates.append((0 if len(label) == len(key) else 1, len(label), doid))
    if not candidates:
        return None, False

    candidates.sort()
    return candidates[0][2], True


# ── Module-level caches ──────────────────────────────────────────────────────

_lookup: dict[str, str] | None = None
_multilingual: dict[tuple[str, str], str] | None = None
_multilingual_folded: dict[str, str] | None = None


def clear_caches() -> None:
    """Drop every module-level cache. Intended for tests and for `--refresh`."""
    global _lookup, _multilingual, _multilingual_folded
    _lookup = None
    _multilingual = None
    _multilingual_folded = None


def _get_lookup() -> dict[str, str]:
    global _lookup
    if _lookup is None:
        _lookup = _load_lookup()
    return _lookup


def _get_multilingual_index() -> dict[tuple[str, str], str]:
    global _multilingual
    if _multilingual is None:
        _multilingual = load_multilingual_index()
    return _multilingual


def _get_multilingual_folded() -> dict[str, str]:
    """Accent-folded view of the multilingual index for tolerant matching."""
    global _multilingual_folded
    if _multilingual_folded is None:
        folded: dict[str, str] = {}
        for (name, _lang), doid in _get_multilingual_index().items():
            folded.setdefault(normalize_key(name, fold_accents=True), doid)
        _multilingual_folded = folded
    return _multilingual_folded


# ── Public API ───────────────────────────────────────────────────────────────


def normalize_disease(name: str, lang: str | None = None) -> tuple[str | None, bool]:
    """Map a disease name, in any supported language, to a DOID identifier.

    Args:
        name: Raw disease name as extracted by the LLM.
        lang: Optional language hint (``en``, ``fr``, ``es``, ``ar``). Detected
            from the text when omitted.

    Returns:
        ``(disease_id, normalized)`` where ``disease_id`` is a DOID string
        such as ``"DOID:12205"`` or ``None`` when nothing matched, and
        ``normalized`` is ``True`` only when an ID was resolved.
    """
    key = normalize_key(name)
    if not key:
        return None, False

    folded = normalize_key(name, fold_accents=True)
    overrides = _normalize_override_keys()

    # 1. Manual overrides win — they exist precisely to outrank bad machine hits.
    if key in overrides:
        return overrides[key], True
    if folded in overrides:
        return overrides[folded], True

    # 2. Multilingual index, same language first.
    index = _get_multilingual_index()
    if index:
        detected = guess_language(name, explicit=lang)
        if (key, detected) in index:
            return index[(key, detected)], True
        if (folded, detected) in index:
            return index[(folded, detected)], True

        # 3. Any language — prefer the detected language, then everything else.
        for candidate_lang in (detected, *[la for la in LANGUAGES if la != detected]):
            hit = index.get((key, candidate_lang)) or index.get((folded, candidate_lang))
            if hit:
                return hit, True

        folded_hit = _get_multilingual_folded().get(folded)
        if folded_hit:
            return folded_hit, True

    lookup = _get_lookup()

    # 4. DOID OBO exact match.
    if key in lookup:
        return lookup[key], True

    # 5. DOID OBO substring match, ranked.
    return _substring_match(key, lookup)
