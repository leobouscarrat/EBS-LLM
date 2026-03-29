"""Geographic normalizer: maps location strings to ISO 3166-1 alpha-2 country codes.

Uses pycountry with fuzzy search as fallback. V1 normalizes to country level only.
"""

import logging

import pycountry

logger = logging.getLogger(__name__)

# Manual overrides for common WHO DON location names not covered by pycountry fuzzy search
_OVERRIDES: dict[str, str] = {
    "drc": "CD",
    "dr congo": "CD",
    "democratic republic of the congo": "CD",
    "congo-kinshasa": "CD",
    "republic of the congo": "CG",
    "republic of congo": "CG",
    "congo-brazzaville": "CG",
    "ivory coast": "CI",
    "côte d'ivoire": "CI",
    "cote d'ivoire": "CI",
    "south korea": "KR",
    "north korea": "KP",
    "laos": "LA",
    "taiwan": "TW",
    "hong kong": "HK",
    "macau": "MO",
    "west bank": "PS",
    "gaza": "PS",
    "palestine": "PS",
    "bolivia": "BO",
    "iran": "IR",
    "russia": "RU",
    "syria": "SY",
    "tanzania": "TZ",
    "venezuela": "VE",
    "vietnam": "VN",
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "uk": "GB",
    "great britain": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
}


def normalize_location(location: str) -> tuple[str | None, bool]:
    """Map a location string to an ISO 3166-1 alpha-2 country code.

    Args:
        location: Raw location string as extracted by the LLM (country, region, or city).

    Returns:
        Tuple of (country_code, normalized) where country_code is a 2-letter ISO code
        (e.g. "BR") or None if no match found, and normalized is True on success.
    """
    key = location.strip().lower()

    # 1. Manual overrides
    if key in _OVERRIDES:
        return _OVERRIDES[key], True

    # 2. Exact lookup by name, alpha-2, or alpha-3
    upper = key.upper()
    by_alpha2 = pycountry.countries.get(alpha_2=upper)
    if by_alpha2:
        return by_alpha2.alpha_2, True
    by_alpha3 = pycountry.countries.get(alpha_3=upper)
    if by_alpha3:
        return by_alpha3.alpha_2, True

    # 3. Fuzzy search (handles spelling variants, common aliases)
    try:
        results = pycountry.countries.search_fuzzy(key)
        if results:
            return results[0].alpha_2, True
    except LookupError:
        pass

    logger.debug("Could not normalize location: %r", location)
    return None, False
