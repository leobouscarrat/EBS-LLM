"""Ad-hoc script: check which _OVERRIDES names are found by the OBO lookup.

For each entry in _OVERRIDES, tries to resolve the name:
  - via OBO exact match
  - via OBO substring match
  - not found (override truly necessary)

Usage:
    uv run python scripts/check_doid_overrides.py
"""

import sys
from pathlib import Path

# Make src importable
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ebs_llm.extractor.normalizer.disease import _OVERRIDES, _load_lookup

print("Loading DOID OBO (will download if absent)…")
lookup = _load_lookup()
print(f"Loaded {len(lookup):,} entries.\n")

results = {"exact": [], "substring": [], "not_found": []}

for name, expected_id in sorted(_OVERRIDES.items()):
    key = name.lower()
    if key in lookup:
        match_type = "exact"
        found_id = lookup[key]
    else:
        found_id = None
        for label, doid in lookup.items():
            if key in label or label in key:
                found_id = doid
                break
        match_type = "substring" if found_id else "not_found"

    id_ok = found_id == expected_id
    marker = "✓" if id_ok else ("✗" if found_id else " ")
    id_info = f"{found_id}" if found_id else "—"
    note = "" if id_ok else f"  ← expected {expected_id}"
    results[match_type].append((name, match_type, id_info, note, marker))

for section, label in [
    ("exact", "EXACT match in OBO (override may be redundant)"),
    ("substring", "SUBSTRING match in OBO (override may be redundant)"),
    ("not_found", "NOT FOUND in OBO (override is necessary)"),
]:
    rows = results[section]
    print(f"── {label} ({len(rows)}) ──────────────────────")
    for name, _, id_info, note, marker in rows:
        print(f"  {marker} {name:<35} {id_info}{note}")
    print()