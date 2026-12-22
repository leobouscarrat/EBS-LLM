"""Geographic normalizer: maps location strings to ISO 3166-1 alpha-2 country codes.

V2 resolution pipeline (issue #13) — first hit wins:

1. :data:`_REGION_OVERRIDES` / :data:`_COUNTRY_ALIASES` — hand-maintained table for
   sub-national regions frequent in WHO DON (North Kivu, DRC provinces, Hejaz, …)
   and for names neither library resolves.
2. ``country_converter`` (coco) — multilingual country names, formal UN spellings
   and ISO alpha-2/alpha-3 codes, matched by coco's per-country regexes.
3. ``geonamescache`` — city → country, restricted to cities of ≥ ``_MIN_CITY_POPULATION``.
4. ``None`` — no match.

Both data sources ship with the package, so normalisation is fully offline. V1
(``pycountry`` fuzzy search) is gone: it mapped ``"Republic of Korea"`` to ``KP``
and returned ``None`` for every French/Spanish name.
"""

import functools
import re
import unicodedata
from typing import Any

import country_converter as coco
import geonamescache

# Cities below this population are ignored when matching — GeoNames holds ~34k
# cities and the long tail produces false positives ("Guinea", "Male", "Lima"…).
_MIN_CITY_POPULATION = 100_000

# Resolution limit: ISO 3166-1 alpha-2.
_ISO2 = "ISO2"

# The bare input may be an ISO code (handled by country-converter before the
# regex index, since some regexes would match a 2-letter string incorrectly).
_ALPHA2_RE = re.compile(r"^[A-Za-z]{2}$")
_ALPHA3_RE = re.compile(r"^[A-Za-z]{3}$")
# Extract the plain code out of a coco ISO2 cell (some hold a regex like "^GB$|^UK$").
_ISO2_RE = re.compile(r"\b([A-Z]{2})\b")

# ── Hand-maintained overrides ────────────────────────────────────────────────
# Keys are accent-folded and lowercased (see :func:`_fold`).

# Sub-national regions / provinces frequent in WHO DON reports. country-converter
# and geonamescache (restricted to cities) do not cover these.
_REGION_OVERRIDES: dict[str, str] = {
    # DRC provinces (25 since the 2015 subdivision) + historic names
    "north kivu": "CD",
    "south kivu": "CD",
    "kivu": "CD",
    "ituri": "CD",
    "haut-uele": "CD",
    "bas-uele": "CD",
    "tshopo": "CD",
    "maniema": "CD",
    "equateur province": "CD",
    "province de l equateur": "CD",
    "kong central": "CD",
    "kwilu": "CD",
    "kwango": "CD",
    "mai-ndombe": "CD",
    "kasai": "CD",
    "kasaï": "CD",
    "kasai central": "CD",
    "kasai oriental": "CD",
    "lomami": "CD",
    "sankuru": "CD",
    "haut-katanga": "CD",
    "haut-lomami": "CD",
    "lualaba": "CD",
    "tanganyika": "CD",
    "katanga": "CD",
    "mongala": "CD",
    "nord-ubangi": "CD",
    "sud-ubangi": "CD",
    "tchopo": "CD",
    "kinshasa province": "CD",
    # Saudi Arabia
    "hejaz": "SA",
    "hijaz": "SA",
    "asir": "SA",
    "najran": "SA",
    "qassim": "SA",
    "riyadh province": "SA",
    # Pakistan
    "sindh": "PK",
    "balochistan": "PK",
    "kp province": "PK",
    "khyber pakhtunkhwa": "PK",
    # India — "Punjab" alone is ambiguous (IN/PK). WHO DON reports overwhelmingly
    # mean the Indian state; the Pakistani side appears as "Punjab province, Pakistan".
    "punjab": "IN",
    "punjab india": "IN",
    "punjab pakistan": "PK",
    # West / Horn of Africa regions seen in alerts
    "darfur": "SD",
    "kordofan": "SD",
    "benishangul-gumuz": "ET",
    "amhara": "ET",
    "oromia": "ET",
    "tigray": "ET",
    "somali region": "ET",
    "northern bahr el ghazal": "SS",
    "unity state": "SS",
    "upper nile": "SS",
}

# Country-level names that neither library resolves reliably. Keys are
# accent-folded. Explicit entries here always beat country-converter, which
# matters for the ambiguous "Congo" family (coco's ``CD`` regex matches a bare
# "congo", while the "Republic of the Congo" should win for that string).
_COUNTRY_ALIASES: dict[str, str] = {
    # The bare string "Congo" in WHO wording means Republic of the Congo;
    # DRC is always spelled out or appears as "DRC"/"DR Congo".
    "congo": "CG",
    "dr congo": "CD",
    "drc": "CD",
    "democratic republic of the congo": "CD",
    "democratic republic of congo": "CD",
    "congo-kinshasa": "CD",
    "republic of the congo": "CG",
    "republic of congo": "CG",
    "congo-brazzaville": "CG",
    "ivory coast": "CI",
    "cote d ivoire": "CI",
    "côte d'ivoire": "CI",
    "south korea": "KR",
    "north korea": "KP",
    "laos": "LA",
    "taiwan": "TW",
    "hong kong": "HK",
    "macau": "MO",
    "macao": "MO",
    "west bank": "PS",
    "west bank and gaza": "PS",
    "occupied palestinian territory": "PS",
    "gaza": "PS",
    "palestine": "PS",
    "syria": "SY",
    "russia": "RU",
    "tanzania": "TZ",
    "venezuela": "VE",
    "vietnam": "VN",
    "moldova": "MD",
    "bolivia": "BO",
    "iran": "IR",
    "usa": "US",
    "us": "US",
    "u.s.": "US",
    "united states": "US",
    "america": "US",
    "uk": "GB",
    "u.k.": "GB",
    "great britain": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "vatican": "VA",
    "vatican city": "VA",
    "swaziland": "SZ",
    "burma": "MM",
    "east timor": "TL",
    "cape verde": "CV",
    "czech republic": "CZ",
    "turkey": "TR",
    "macedonia": "MK",
    "holland": "NL",
    "the netherlands": "NL",
}

# Merged table consulted first (regions then countries — both are explicit
# overrides, and the two key spaces do not overlap). Keys are run through
# :func:`_fold` so hand-written entries need no special casing ("Haut-Katanga"
# → "haut katanga", "Kasaï" → "kasai").
_OVERRIDES_RAW: dict[str, str] = {**_REGION_OVERRIDES, **_COUNTRY_ALIASES}
_OVERRIDES: dict[str, str] = {}

# French and Spanish names seen in WHO / ProMED / ECDC feeds. country-converter
# only ships the *English* name table (its README: "a regular expression which
# aim to match all English versions of a specific country name"), so the
# multilingual coverage the issue asks for is carried here, by country.
_FR_ES_NAMES: dict[str, tuple[str, ...]] = {
    "AR": ("Argentine",),
    "AT": ("Autriche", "Austria"),
    "BD": ("Bangladesh",),
    "BE": ("Belgique", "Bélgica"),
    "BF": ("Burkina Faso",),
    "BO": ("Bolivie", "Bolivia"),
    "BR": ("Brésil", "Brasil"),
    "CA": ("Canada", "Canadá"),
    "CD": ("République démocratique du Congo", "República Democrática del Congo"),
    "CG": ("République du Congo", "República del Congo"),
    "CH": ("Suisse", "Suiza"),
    "CI": ("Côte d'Ivoire", "Costa de Marfil"),
    "CM": ("Cameroun", "Camerún"),
    "CN": ("Chine", "China"),
    "CO": ("Colombie", "Colombia"),
    "CU": ("Cuba",),
    "CZ": ("Tchéquie", "República Checa"),
    "DE": ("Allemagne", "Alemania"),
    "DK": ("Danemark", "Dinamarca"),
    "DZ": ("Algérie", "Argelia"),
    "EC": ("Équateur", "Ecuador"),
    "EG": ("Égypte", "Egipto"),
    "ES": ("Espagne", "España"),
    "ET": ("Éthiopie", "Etiopía"),
    "FI": ("Finlande", "Finlandia"),
    "FR": ("France", "Francia"),
    "GB": ("Royaume-Uni", "Reino Unido"),
    "GN": ("Guinée", "Guinea"),
    "GR": ("Grèce", "Grecia"),
    "GT": ("Guatemala",),
    "HT": ("Haïti", "Haití"),
    "ID": ("Indonésie", "Indonesia"),
    "IE": ("Irlande", "Irlanda"),
    "IN": ("Inde", "India"),
    "IQ": ("Irak", "Iraq"),
    "IR": ("Iran",),
    "IT": ("Italie", "Italia"),
    "JO": ("Jordanie", "Jordania"),
    "JP": ("Japon", "Japón"),
    "KE": ("Kenya", "Kenia"),
    "KH": ("Cambodge", "Camboya"),
    "KP": ("Corée du Nord", "Corea del Norte"),
    "KR": ("Corée du Sud", "Corea del Sur"),
    "LB": ("Liban", "Líbano"),
    "LR": ("Libéria", "Liberia"),
    "LY": ("Libye", "Libia"),
    "MA": ("Maroc", "Marruecos"),
    "MG": ("Madagascar",),
    "ML": ("Mali",),
    "MM": ("Birmanie", "Myanmar"),
    "MR": ("Mauritanie", "Mauritania"),
    "MW": ("Malawi",),
    "MX": ("Mexique", "México"),
    "MY": ("Malaisie", "Malasia"),
    "MZ": ("Mozambique",),
    "NE": ("Niger",),
    "NG": ("Nigéria", "Nigeria"),
    "NL": ("Pays-Bas", "Países Bajos"),
    "NO": ("Norvège", "Noruega"),
    "NP": ("Népal", "Nepal"),
    "NZ": ("Nouvelle-Zélande", "Nueva Zelanda"),
    "OM": ("Oman", "Omán"),
    "PE": ("Pérou", "Perú"),
    "PH": ("Philippines", "Filipinas"),
    "PK": ("Pakistan", "Pakistán"),
    "PL": ("Pologne", "Polonia"),
    "PS": ("Palestine", "Palestina"),
    "PT": ("Portugal",),
    "PY": ("Paraguay",),
    "QA": ("Qatar", "Catar"),
    "RO": ("Roumanie", "Rumania"),
    "RU": ("Russie", "Rusia"),
    "RW": ("Rwanda",),
    "SA": ("Arabie saoudite", "Arabia Saudita"),
    "SD": ("Soudan", "Sudán"),
    "SE": ("Suède", "Suecia"),
    "SG": ("Singapour", "Singapur"),
    "SN": ("Sénégal", "Senegal"),
    "SO": ("Somalie", "Somalia"),
    "SS": ("Soudan du Sud", "Sudán del Sur"),
    "SY": ("Syrie", "Siria"),
    "TD": ("Tchad", "Chad"),
    "TG": ("Togo",),
    "TH": ("Thaïlande", "Tailandia"),
    "TN": ("Tunisie", "Túnez"),
    "TR": ("Turquie", "Turquía"),
    "TW": ("Taïwan", "Taiwán"),
    "TZ": ("Tanzanie", "Tanzania"),
    "UA": ("Ukraine", "Ucrania"),
    "UG": ("Ouganda", "Uganda"),
    "US": ("États-Unis", "Estados Unidos", "États-Unis d'Amérique"),
    "UY": ("Uruguay",),
    "VE": ("Venezuela",),
    "VN": ("Viêt Nam", "Vietnam"),
    "YE": ("Yémen", "Yemen"),
    "ZA": ("Afrique du Sud", "Sudáfrica"),
    "ZM": ("Zambie", "Zambia"),
    "ZW": ("Zimbabwe",),
}

# Folded French/Spanish name → ISO2. Built lazily on first use (see
# :func:`_multilingual`) because it depends on :func:`_fold`.
_MULTILINGUAL: dict[str, str] = {}


def _multilingual() -> dict[str, str]:
    """Return the folded French/Spanish name → ISO2 table, building it once.

    Returns:
        Mapping from folded name to ISO 3166-1 alpha-2 code.
    """
    if not _MULTILINGUAL:
        for iso2, names in _FR_ES_NAMES.items():
            for name in names:
                _MULTILINGUAL[_fold(name)] = iso2
    return _MULTILINGUAL


def _overrides() -> dict[str, str]:
    """Return the folded manual override table (regions + country aliases).

    Returns:
        Mapping from folded location name to ISO 3166-1 alpha-2 code.
    """
    if not _OVERRIDES:
        for name, iso2 in _OVERRIDES_RAW.items():
            _OVERRIDES[_fold(name)] = iso2
    return _OVERRIDES


def _fold(value: str) -> str:
    """Lowercase, strip accents and collapse punctuation/whitespace.

    ``"Côte d'Ivoire"`` → ``"cote d ivoire"``; ``"Équateur"`` → ``"equateur"``.

    Args:
        value: Raw location string.

    Returns:
        A comparison key safe to look up in the override tables.
    """
    decomposed = unicodedata.normalize("NFKD", value)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    lowered = without_accents.lower()
    # Drop apostrophes entirely, turn any other non-alphanumeric into a space.
    lowered = lowered.replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", " ", lowered).strip()


# ── country-converter regex index ────────────────────────────────────────────
# coco's ``convert()`` is exact-name only for its name tables — it knows the
# formal UN spellings ("Republic of Korea") but not "Allemagne" or "España".
# Each country row carries a hand-tuned regex (and an "obsolete" alias column),
# which is what makes multilingual/formal matching work. We compile those once
# and match the input against them ourselves; that keeps the result
# deterministic and avoids coco's global logger chatter on every miss.


@functools.lru_cache(maxsize=1)
def _converter() -> coco.CountryConverter:
    """Return the process-wide country-converter instance (data table loaded once).

    Returns:
        A shared :class:`country_converter.CountryConverter`.
    """
    return coco.CountryConverter()


def _iso3_to_iso2(table: Any) -> dict[str, str]:
    """Map ISO3 → plain ISO2 code from coco's data table.

    Args:
        table: ``country_converter.CountryConverter().data``.

    Returns:
        Mapping from ISO alpha-3 to ISO alpha-2, skipping rows without a code.
    """
    mapping: dict[str, str] = {}
    for iso3, iso2 in zip(table["ISO3"], table["ISO2"], strict=True):
        if not isinstance(iso3, str) or not isinstance(iso2, str):
            continue
        match = _ISO2_RE.search(iso2)
        if match:
            mapping[iso3] = match.group(1)
    return mapping


@functools.lru_cache(maxsize=1)
def _country_patterns() -> tuple[tuple[str, re.Pattern[str]], ...]:
    """Compile coco's per-country regexes + obsolete aliases, longest first.

    Returns:
        Tuple of ``(iso2, pattern)`` pairs sorted by pattern length (descending)
        so the most specific expression matches first.
    """
    table = _converter().data
    # ISO2 is used as a value column here: for a few countries coco's own ISO2
    # cell holds a regex (e.g. GB → "^GB$|^UK$") instead of the plain code.
    iso3_to_iso2 = _iso3_to_iso2(table)

    entries: list[tuple[int, str, re.Pattern[str]]] = []
    for _, row in table.iterrows():
        iso3 = row.get("ISO3")
        iso2 = iso3_to_iso2.get(str(iso3))
        if not iso2:
            continue
        sources: list[str] = []
        regex = row.get("regex")
        if isinstance(regex, str) and regex.strip():
            sources.append(regex)
        obsolete = row.get("obsolete")
        if isinstance(obsolete, str) and obsolete.strip():
            # Comma-separated historic names, e.g. "Ceylon, Serendib".
            names = [n.strip() for n in obsolete.split(",") if n.strip()]
            sources.append("|".join(f"^{re.escape(n)}$" for n in names))
        for source in sources:
            try:
                entries.append((len(source), iso2, re.compile(source, re.IGNORECASE)))
            except re.error:  # pragma: no cover — coco ships valid regexes
                continue

    entries.sort(key=lambda e: -e[0])
    return tuple((iso2, pattern) for _, iso2, pattern in entries)


@functools.lru_cache(maxsize=1)
def _country_keywords() -> tuple[tuple[str, str], ...]:
    """Index the *distinctive* country word behind each regex for a final retry.

    The regexes are deliberately strict (coco's ``NG`` regex is the bare word
    ``nigeria``, anchored nowhere), so a value like ``"Nigeriana"`` or
    ``"Republic of Korea"`` can slip through. This index maps the longest plain
    word of each country name to its ISO2 and is only consulted when every
    other step missed.

    Returns:
        Tuple of ``(folded keyword, iso2)`` pairs sorted by keyword length
        (descending), so the most specific word wins.
    """
    table = _converter().data
    iso3_to_iso2 = _iso3_to_iso2(table)
    # Words that appear in many country names and would be ambiguous on their own.
    stopwords = {
        "the",
        "of",
        "and",
        "republic",
        "democratic",
        "people",
        "islands",
        "states",
        "united",
        "state",
        "federation",
        "kingdom",
        "saint",
        "sao",
        "south",
        "north",
        "new",
        "territory",
        "province",
        "region",
        # Continental/derived modifiers: "West Africa", "Horn of Africa" and
        # "African Union" are not South Africa.
        "africa",
        "african",
        "america",
        "american",
        "europe",
        "european",
        "asia",
        "asian",
        "middle",
        "east",
        "west",
        "central",
        "guinea",
    }

    best: dict[str, tuple[int, str]] = {}
    for _, row in table.iterrows():
        iso2 = iso3_to_iso2.get(str(row.get("ISO3")))
        if not iso2:
            continue
        for column in ("name_short", "name_official"):
            value = row.get(column)
            if not isinstance(value, str):
                continue
            for word in re.split(r"[^A-Za-z]+", value):
                key = _fold(word)
                if len(key) < 4 or key in stopwords:
                    continue
                best[key] = (len(key), iso2)

    return tuple(sorted(((key, iso2) for key, (_, iso2) in best.items()), key=lambda e: -len(e[0])))


def _lookup_iso_code(value: str) -> str | None:
    """Resolve a bare ISO 3166-1 alpha-2 or alpha-3 code.

    Args:
        value: The raw, stripped location string.

    Returns:
        Uppercased alpha-2 code, or ``None`` when *value* is not a known code.
    """
    if _ALPHA2_RE.match(value):
        source = _ISO2
    elif _ALPHA3_RE.match(value):
        source = "ISO3"
    else:
        return None

    try:
        result = _converter().convert(names=value, src=source, to=_ISO2, not_found=None)
    except (KeyError, ValueError):  # pragma: no cover — coco raises on unknown src only
        return None
    if isinstance(result, str) and _ALPHA2_RE.match(result):
        return result.upper()
    # coco echoes the input when it cannot convert it.
    return None


def _lookup_country(key: str) -> str | None:
    """Match a folded location string against country-converter's regexes.

    Args:
        key: Accent-folded, lowercased location string.

    Returns:
        ISO 3166-1 alpha-2 code, or ``None`` when nothing matches.
    """
    for iso2, pattern in _country_patterns():
        if pattern.search(key):
            return iso2
    return None


def _lookup_keyword(key: str) -> str | None:
    """Resolve a country from the longest distinctive word in the location string.

    Last resort before giving up — handles a regex miss such as
    ``"Korea, Republic of"`` (coco's KR regex is negative-lookahead heavy) or a
    country name embedded in a longer phrase.

    Args:
        key: Accent-folded, lowercased location string.

    Returns:
        ISO 3166-1 alpha-2 code, or ``None`` when no country word is present.
    """
    tokens = set(key.split())
    for keyword, iso2 in _country_keywords():
        if keyword in tokens:
            return iso2
    return None


# ── geonamescache city index ─────────────────────────────────────────────────


@functools.lru_cache(maxsize=1)
def _city_index() -> dict[str, str]:
    """Build a ``{city name (accent-folded): iso2}`` index of major cities.

    Only cities with a population of at least :data:`_MIN_CITY_POPULATION` are
    indexed; when two countries share a city name the most populous city wins.

    Returns:
        Mapping from folded city name to ISO 3166-1 alpha-2 code.
    """
    geonames = geonamescache.GeonamesCache()
    best: dict[str, tuple[int, str]] = {}

    for city in geonames.get_cities().values():
        population = city.get("population") or 0
        if population < _MIN_CITY_POPULATION:
            continue
        iso2 = city.get("countrycode")
        name = city.get("name")
        if not isinstance(iso2, str) or not isinstance(name, str):
            continue
        key = _fold(name)
        if not key:
            continue
        current = best.get(key)
        if current is None or population > current[0]:
            best[key] = (population, iso2)

    return {key: iso2 for key, (_, iso2) in best.items()}


def _lookup_city(key: str) -> str | None:
    """Resolve a location string to a country via major-city names.

    Tries the whole string first, then the longest space-separated suffix and
    prefix, so values like ``"Wuhan Province"`` or ``"outbreak in Nairobi"``
    still resolve.

    Args:
        key: Accent-folded, lowercased location string.

    Returns:
        ISO 3166-1 alpha-2 code, or ``None`` when no major city matches.
    """
    index = _city_index()
    if key in index:
        return index[key]

    tokens = key.split()
    if len(tokens) < 2:
        return None

    # Longest suffix, then longest prefix ("Wuhan Province" / "Nairobi outbreak").
    for size in range(len(tokens) - 1, 0, -1):
        probe = " ".join(tokens[-size:])
        if probe in index:
            return index[probe]
    for size in range(len(tokens) - 1, 0, -1):
        probe = " ".join(tokens[:size])
        if probe in index:
            return index[probe]
    return None


def normalize_location(location: Any) -> tuple[str | None, bool]:
    """Map a location string to an ISO 3166-1 alpha-2 country code.

    Resolution order: manual overrides → country-converter → geonamescache
    (major cities) → ``None``.

    Args:
        location: Raw location string as extracted by the LLM (country, region,
            or city). ``None`` and blank strings are tolerated and return a miss.

    Returns:
        Tuple of (country_code, normalized) where country_code is a 2-letter ISO
        code (e.g. ``"BR"``) or ``None`` if no match found, and normalized is
        ``True`` on success.
    """
    if not isinstance(location, str):
        return None, False

    stripped = location.strip()
    if not stripped:
        return None, False

    # 1. Manual overrides (regions + hard aliases + French/Spanish names)
    folded = _fold(stripped)
    override = _overrides().get(folded) or _multilingual().get(folded)
    if override:
        return override, True

    # 2. Bare ISO 3166-1 alpha-2 / alpha-3 codes ("DE", "DEU")
    iso2 = _lookup_iso_code(stripped)
    if iso2:
        return iso2, True

    # 3. country-converter regexes (formal UN spellings, synonyms, multi-word names)
    iso2 = _lookup_country(folded)
    if iso2:
        return iso2, True

    # 4. geonamescache (city → country, major cities only)
    iso2 = _lookup_city(folded)
    if iso2:
        return iso2, True

    # 5. Distinctive country word anywhere in the string ("Korea, Republic of")
    iso2 = _lookup_keyword(folded)
    if iso2:
        return iso2, True

    # 6. No match
    return None, False
