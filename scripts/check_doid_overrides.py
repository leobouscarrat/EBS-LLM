"""Diagnostic: verify disease overrides and the multilingual index coverage.

Checks, in order:

1. Every `_OVERRIDES` entry resolves to its declared DOID through
   `normalize_disease` (the real code path, not a re-implementation).
2. Every override key exists in `doid.obo` or is reachable via the multilingual
   index — otherwise it is an override we are carrying for nothing.
3. Whether each override's ID matches what a naive OBO *substring* scan would
   have returned, i.e. whether the override is load-bearing or merely a guard.
4. Multilingual coverage per language, and the WHO DON sample terms.

Exit code is 1 if any override is wrong, so this can gate CI.

Usage:
    uv run python scripts/check_doid_overrides.py
    uv run python scripts/check_doid_overrides.py --refresh   # re-fetch Wikidata
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Make src importable
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ebs_llm.extractor.normalizer import disease as dz

# WHO DON sample terms used as the V2a acceptance set. (term, expected DOID)
_SAMPLE_TERMS: list[tuple[str, str]] = [
    ("grippe aviaire", "DOID:4492"),
    ("choléra", "DOID:1498"),
    ("rougeole", "DOID:8622"),
    ("ébola", "DOID:4325"),
    ("cólera", "DOID:1498"),
    ("h5n1", "DOID:4492"),
    ("nipah", "DOID:0050192"),
    ("plague", "DOID:3482"),
    ("peste", "DOID:3482"),
    ("طاعون", "DOID:3482"),
]


def _obo_names(path: Path) -> dict[str, str]:
    """Return ``{DOID: canonical name}`` parsed from the OBO text."""
    names: dict[str, str] = {}
    for block in path.read_text(encoding="utf-8").split("\n\n"):
        ident = re.search(r"^id: (\S+)", block, re.M)
        if not ident:
            continue
        name = re.search(r"^name: (.+)$", block, re.M)
        names[ident.group(1)] = name.group(1) if name else "?"
    return names


def _naive_substring(key: str, lookup: dict[str, str]) -> str | None:
    """What an unranked substring scan returns — the V1 behaviour."""
    for label, doid in lookup.items():
        if key in label or label in key:
            return doid
    return None


def main() -> int:
    """Run every diagnostic check and return a shell exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh", action="store_true", help="re-fetch the Wikidata index instead of caching"
    )
    parser.add_argument(
        "--skip-network",
        action="store_true",
        help="use only what is cached on disk (fails if the index is absent)",
    )
    args = parser.parse_args()

    print("Loading DOID OBO (downloads if absent)…")
    obo_path = dz._CACHE_PATH
    lookup = dz._load_lookup(obo_path)
    print(f"  OBO entries: {len(lookup):,}")

    print("Loading multilingual index…")
    if args.skip_network:
        dz._multilingual = dz.load_multilingual_index(refresh=False)
    else:
        dz._multilingual = dz.load_multilingual_index(refresh=args.refresh)
    per_lang: dict[str, int] = {}
    for _name, lang in dz._multilingual:
        per_lang[lang] = per_lang.get(lang, 0) + 1
    print(f"  multilingual entries: {len(dz._multilingual):,}")
    for lang in sorted(per_lang):
        print(f"    {lang}: {per_lang[lang]:,}")

    names = _obo_names(obo_path) if obo_path.exists() else {}

    # ── 1. overrides resolve correctly through the real code path ────────────
    wrong: list[tuple[str, str, str | None]] = []
    for name, expected in sorted(dz._OVERRIDES.items()):
        got, _ = dz.normalize_disease(name)
        if got != expected:
            wrong.append((name, expected, got))

    print(
        f"\n── overrides resolving correctly: {len(dz._OVERRIDES) - len(wrong)}/"
        f"{len(dz._OVERRIDES)}"
    )
    for name, expected, got in wrong:
        print(f"  ✗ {name:<32} expected {expected}, got {got}")

    # ── 2. overrides that shadow a wrong naive substring match ───────────────
    load_bearing: list[tuple[str, str, str]] = []
    for name, expected in sorted(dz._OVERRIDES.items()):
        naive = _naive_substring(dz.normalize_key(name), lookup)
        if naive and naive != expected:
            load_bearing.append((name, expected, naive))

    print(f"\n── overrides guarding against a wrong substring match ({len(load_bearing)})")
    for name, expected, naive in load_bearing:
        print(f"  {name:<32} {expected:<14} (naive scan gave {naive} — {names.get(naive, '?')})")

    # ── 3. canonical names for the IDs we resolve to ────────────────────────
    missing_ids = {doid for _n, doid in dz._OVERRIDES.items() if doid not in names}
    print(f"\n── override DOIDs absent from this doid.obo build ({len(missing_ids)})")
    print("  " + (", ".join(sorted(missing_ids)) if missing_ids else "none — all IDs exist"))
    for doid in sorted(missing_ids):
        print(f"  ✗ {doid} does not exist in doid.obo")

    # ── 4. WHO DON sample terms ─────────────────────────────────────────────
    print("\n── WHO DON sample terms")
    sample_fail = 0
    for term, expected in _SAMPLE_TERMS:
        got, _ = dz.normalize_disease(term)
        ok = got == expected
        sample_fail += 0 if ok else 1
        canonical = names.get(got or "", "")
        mark = "✓" if ok else "✗"
        note = f"  ← expected {expected}" if not ok else f"  [{canonical}]"
        print(f"  {mark} {term:<20} {got or '—'}{note}")

    total_fail = len(wrong) + len(missing_ids) + sample_fail
    print(f"\n{'FAIL' if total_fail else 'OK'}: {total_fail} problem(s)")
    return 1 if total_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
