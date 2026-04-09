"""Novelty scorer: compares extracted EpiEvents against the Knowledge Base (KB).

KB = table kb_edges in SQLite, each row = (disease, location, population, epi_status,
     first_seen, last_seen, article_count).

Scoring rules (see SPEC §5.3 — values provisional, to be calibrated):
  - (disease, location) absent from KB                → 1.0
  - last_seen > expiry_days ago                       → 0.9  (re-emergence)
  - epi_status changed from known state               → 0.8
  - known event, same status (recent)                 → 0.1
"""

import logging
from datetime import UTC, datetime, timedelta

from ..config import config
from ..db import get_connection
from ..schemas import EpiEvent, NoveltyResult

logger = logging.getLogger(__name__)


# ── KB read/write ─────────────────────────────────────────────────────────────


def _kb_keys(event: EpiEvent) -> tuple[str, str]:
    """Return (disease_key, location_key) for KB lookup.

    Uses normalised identifiers when available (disease_id, country_code),
    falling back to lowercase raw strings so that un-normalised events
    are still comparable across runs.

    Args:
        event: An ``EpiEvent`` or ``NormalizedEpiEvent``.

    Returns:
        A 2-tuple of strings used as keys in ``kb_edges``.
    """
    disease_key = getattr(event, "disease_id", None) or event.disease.lower()
    location_key = getattr(event, "country_code", None) or event.location.lower()
    return disease_key, location_key


def _get_kb_edge(conn, disease: str, location: str, population: str) -> dict | None:
    """Fetch a KB arc from the database.

    Args:
        conn: Open SQLite connection.
        disease: Disease key (disease_id or lowercased name).
        location: Location key (country_code or lowercased name).
        population: Population type ("human", "animal", "vegetal", "unknown").

    Returns:
        Row as a dict with keys (disease, location, population, epi_status,
        first_seen, last_seen, article_count), or None if not found.
    """
    row = conn.execute(
        "SELECT * FROM kb_edges WHERE disease=? AND location=? AND population=?",
        (disease, location, population),
    ).fetchone()
    return dict(row) if row else None


def _upsert_kb_edge(conn, event: EpiEvent, now: str) -> None:
    """Insert or update a KB arc for a given event.

    If the arc (disease, location, population) already exists, updates
    epi_status, last_seen, and increments article_count.
    Otherwise inserts a new row with first_seen = last_seen = now.

    Args:
        conn: Open SQLite connection.
        event: The epidemiological event to persist.
        now: ISO 8601 timestamp string for this update.
    """
    disease_key, location_key = _kb_keys(event)
    existing = _get_kb_edge(conn, disease_key, location_key, event.population)
    if existing:
        conn.execute(
            """UPDATE kb_edges
               SET epi_status=?, last_seen=?, article_count=article_count+1
               WHERE disease=? AND location=? AND population=?""",
            (event.epi_status, now, disease_key, location_key, event.population),
        )
    else:
        conn.execute(
            """INSERT INTO kb_edges (disease, location, population, epi_status,
               first_seen, last_seen, article_count)
               VALUES (?, ?, ?, ?, ?, ?, 1)""",
            (disease_key, location_key, event.population, event.epi_status, now, now),
        )


# ── Scoring logic ─────────────────────────────────────────────────────────────


def score_event(event: EpiEvent, db_path: str | None = None) -> NoveltyResult:
    """Score a single EpiEvent for novelty against the Knowledge Base.

    Applies the following rules in priority order (see SPEC §5.3):
      1. Arc (disease, location, population) absent from KB → score 1.0
      2. Arc present but last_seen > kb_expiry_days ago    → score 0.9  (re-emergence)
      3. Arc present, epi_status changed (and not unknown) → score 0.8  (status transition)
      4. Arc present, same status, recent                  → score 0.1  (known event)

    Does NOT update the KB — call update_kb() separately after deciding to keep the article.

    Args:
        event: The epidemiological event to score.
        db_path: Path to the SQLite database. Defaults to config.db_path.

    Returns:
        NoveltyResult with score ∈ [0, 1] and a human-readable reason string.
    """
    disease_key, location_key = _kb_keys(event)
    with get_connection(db_path) as conn:
        edge = _get_kb_edge(conn, disease_key, location_key, event.population)

    if edge is None:
        return NoveltyResult(
            score=1.0,
            reason=f"({event.disease}, {event.location}) not seen before in KB.",
        )

    last_seen = datetime.fromisoformat(edge["last_seen"]).replace(tzinfo=UTC)
    expiry = timedelta(days=config.kb_expiry_days)
    now = datetime.now(tz=UTC)

    if (now - last_seen) > expiry:
        return NoveltyResult(
            score=0.9,
            reason=(
                f"({event.disease}, {event.location}) last seen "
                f"{(now - last_seen).days} days ago (>{config.kb_expiry_days}d expiry)."
            ),
        )

    if edge["epi_status"] != event.epi_status and event.epi_status != "unknown":
        return NoveltyResult(
            score=0.8,
            reason=(
                f"epi_status changed: {edge['epi_status']} → {event.epi_status} "
                f"for ({event.disease}, {event.location})."
            ),
        )

    return NoveltyResult(
        score=0.1,
        reason=(
            f"({event.disease}, {event.location}) already known with "
            f"status '{edge['epi_status']}', last seen {last_seen.date()}."
        ),
    )


def score_events(events: list[EpiEvent], db_path: str | None = None) -> list[NoveltyResult]:
    """Score each event in a list independently against the KB.

    Args:
        events: List of epidemiological events to score.
        db_path: Path to the SQLite database. Defaults to config.db_path.

    Returns:
        List of NoveltyResult, one per event, in the same order as input.
    """
    return [score_event(e, db_path=db_path) for e in events]


def article_novelty_score(events: list[EpiEvent], db_path: str | None = None) -> NoveltyResult:
    """Compute the aggregate novelty score for an article from its extracted events.

    The article score is the maximum across all individual event scores —
    a single highly novel event makes the whole article novel.

    Args:
        events: List of events extracted from the article (may be empty).
        db_path: Path to the SQLite database. Defaults to config.db_path.

    Returns:
        NoveltyResult with score 0.0 and an explanatory reason if events is empty,
        otherwise the NoveltyResult of the most novel event.
    """
    if not events:
        return NoveltyResult(score=0.0, reason="No epidemiological events extracted.")

    results = score_events(events, db_path=db_path)
    best = max(results, key=lambda r: r.score)
    return best


def update_kb(events: list[EpiEvent], db_path: str | None = None) -> None:
    """Persist a list of events into the Knowledge Base (upsert).

    For each event, inserts a new KB arc or updates the existing one
    (epi_status, last_seen, article_count). Should be called AFTER scoring,
    once the article has been accepted (score_final >= interest_threshold).

    Args:
        events: List of epidemiological events to persist.
        db_path: Path to the SQLite database. Defaults to config.db_path.
    """
    now = datetime.now(UTC).isoformat()
    with get_connection(db_path) as conn:
        for event in events:
            _upsert_kb_edge(conn, event, now)
    logger.info("KB updated with %d event(s).", len(events))


# ── Combined final score ──────────────────────────────────────────────────────


def final_score(score_interest: float, score_novelty: float) -> float:
    """Compute the weighted final score combining interest and novelty.

    Formula: α × score_novelty + (1 - α) × score_interest
    where α = config.alpha (default 0.65, novelty-first).

    Args:
        score_interest: Relevance score from the LLM filter, in [0, 1].
        score_novelty: Novelty score from the KB scorer, in [0, 1].

    Returns:
        Final score in [0, 1]. Higher = more worth reviewing.
    """
    return config.alpha * score_novelty + (1 - config.alpha) * score_interest
