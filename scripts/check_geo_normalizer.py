"""Ad-hoc script: stress-test the geographic normalizer with real WHO DON cases.

Tests four categories:
  - Country names (English, French, Spanish, Arabic transliterations)
  - City names → expected country
  - Region / sub-national names → expected country
  - Ambiguous / edge cases

Usage:
    uv run python scripts/check_geo_normalizer.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ebs_llm.extractor.normalizer.geo import normalize_location

# (input, expected_iso2, label)
CASES = [
    # ── Country names – English ───────────────────────────────────────────────
    ("Democratic Republic of the Congo", "CD", "country-en"),
    ("DRC", "CD", "country-en"),
    ("United States of America", "US", "country-en"),
    ("USA", "US", "country-en"),
    ("United Kingdom", "GB", "country-en"),
    ("Viet Nam", "VN", "country-en"),
    ("Lao People's Democratic Republic", "LA", "country-en"),
    ("Iran (Islamic Republic of)", "IR", "country-en"),
    ("Republic of Korea", "KR", "country-en"),
    # ── Country names – French (ProMED FR, sources OMS FR) ────────────────────
    ("République démocratique du Congo", "CD", "country-fr"),
    ("États-Unis", "US", "country-fr"),
    ("Royaume-Uni", "GB", "country-fr"),
    ("Allemagne", "DE", "country-fr"),
    ("Chine", "CN", "country-fr"),
    ("Côte d'Ivoire", "CI", "country-fr"),
    # ── Country names – Spanish (ProMED ES) ───────────────────────────────────
    ("Estados Unidos", "US", "country-es"),
    ("Brasil", "BR", "country-es"),
    ("Alemania", "DE", "country-es"),
    # ── Cities → country ──────────────────────────────────────────────────────
    ("Kinshasa", "CD", "city"),
    ("Lagos", "NG", "city"),
    ("Wuhan", "CN", "city"),
    ("Riyadh", "SA", "city"),
    ("Jeddah", "SA", "city"),
    ("Karachi", "PK", "city"),
    ("Nairobi", "KE", "city"),
    ("Dakar", "SN", "city"),
    # ── Regions / provinces → country ────────────────────────────────────────
    ("North Kivu", "CD", "region"),
    ("Équateur province", "CD", "region"),
    ("Wuhan province", "CN", "region"),
    ("Punjab", "IN", "region"),          # ambiguous IN/PK
    ("Sindh", "PK", "region"),
    ("Hejaz", "SA", "region"),
    ("Île-de-France", "FR", "region"),
    # ── Edge cases ────────────────────────────────────────────────────────────
    ("West Africa", None, "edge"),       # sub-continental zone
    ("Horn of Africa", None, "edge"),
    ("Unknown", None, "edge"),
]

counts = {"ok": 0, "wrong": 0, "none_ok": 0, "none_fail": 0}
rows_by_category: dict[str, list] = {}

for location, expected, category in CASES:
    code, normalized = normalize_location(location)
    if expected is None:
        ok = code is None
        symbol = "✓" if ok else "✗"
        counts["none_ok" if ok else "none_fail"] += 1
    else:
        ok = code == expected
        symbol = "✓" if ok else "✗"
        counts["ok" if ok else "wrong"] += 1

    got = code if code else "—"
    exp = expected if expected else "—"
    note = "" if ok else f"  ← expected {exp}"
    rows_by_category.setdefault(category, []).append((symbol, location, got, note))

category_labels = {
    "country-en": "Country names — English",
    "country-fr": "Country names — French",
    "country-es": "Country names — Spanish",
    "city":       "City → country",
    "region":     "Region / province → country",
    "edge":       "Edge cases (expect None)",
}

for cat, label in category_labels.items():
    rows = rows_by_category.get(cat, [])
    n_ok = sum(1 for r in rows if r[0] == "✓")
    print(f"\n── {label}  ({n_ok}/{len(rows)}) ──────────────────────")
    for symbol, location, got, note in rows:
        print(f"  {symbol} {location:<40} → {got}{note}")

total = len(CASES)
ok_total = counts["ok"] + counts["none_ok"]
print(f"\n{'─'*60}")
print(f"Total: {ok_total}/{total} correct")
print(f"  Country exact:  {counts['ok']} ok  |  {counts['wrong']} wrong")
print(f"  Expect-None:    {counts['none_ok']} ok  |  {counts['none_fail']} wrong")