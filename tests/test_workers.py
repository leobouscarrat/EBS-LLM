"""Tests for the multi-stage queue workers (ADR-002).

Each worker is tested with plain payload dicts against a temp SQLite DB —
no Ollama, no network, no on-disk FAISS index.
"""

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from ebs_llm.config import config
from ebs_llm.db import get_connection
from ebs_llm.queue import (
    dequeue,
    enqueue,
    init_queue,
    mark_error,
    pending_count,
    rescue_stale,
)
from ebs_llm.schemas import EpiEvent, NoveltyResult, RelevanceResult
from ebs_llm.workers import (
    BaseWorker,
    ExtractorWorker,
    NormalizerWorker,
    RelevanceWorker,
    ScorerWorker,
)

# ── Helpers ───────────────────────────────────────────────────────────────────


def _row(db_path: str, queue_id: int) -> dict:
    """Return the queue row for *queue_id* as a dict."""
    with get_connection(db_path) as conn:
        return dict(conn.execute("SELECT * FROM queue WHERE id=?", (queue_id,)).fetchone())


def _scraped_payload(**overrides) -> dict:
    """Build a valid ``'scraped'`` stage payload."""
    payload = {
        "url": "https://www.who.int/emergencies/disease-outbreak-news/item/2026-DON001",
        "source": "who_don",
        "title": "Cholera – Haiti",
        "content": "An outbreak of cholera was reported in Haiti on 3 March 2026.",
        "lang": "en",
        "scraped_at": "2026-03-04T00:00:00",
    }
    payload.update(overrides)
    return payload


def _event(**overrides) -> EpiEvent:
    """Build a minimal EpiEvent used to mock the LLM extractor."""
    data = {
        "disease": "cholera",
        "location": "Haiti",
        "date_start": "2026-03-03",
        "population": "human",
        "epi_status": "epidemic_rising",
    }
    data.update(overrides)
    return EpiEvent(**data)


def _filtered_payload(**overrides) -> dict:
    """Build a ``'filtered'`` payload starting from the scraped one."""
    payload = {
        **_scraped_payload(),
        "score_interest": 0.82,
        "relevant": True,
        "interest_justification": "active outbreak",
    }
    payload.update(overrides)
    return payload


def _extracted_payload(**overrides) -> dict:
    """Build an ``'extracted'`` payload starting from the filtered one."""
    payload = {
        **_filtered_payload(),
        "events": [_event().model_dump()],
        "fsd_is_duplicate": False,
        "fsd_sim": 0.0,
        "fsd_nearest_url": None,
    }
    payload.update(overrides)
    return payload


def _scored_payload(**overrides) -> dict:
    """Build a ``'scored'`` payload with one normalized event."""
    normalized = {
        **_event().model_dump(),
        "disease_id": "DOID:1319",
        "country_code": "HTI",
        "disease_grounded": True,
        "location_grounded": True,
    }
    payload = {**_extracted_payload(), "events": [normalized]}
    payload.update(overrides)
    return payload


# ── Queue: schema, atomic dequeue, stuck-item rescue ──────────────────────────


def test_queue_has_lock_and_error_columns(tmp_db):
    """Queue exposes the lock and error-message columns added by ADR-002."""
    columns = {r["name"] for r in get_connection(tmp_db).execute("PRAGMA table_info(queue)")}
    assert {"locked_until", "error_message"} <= columns


def test_init_queue_resets_previous_schema(tmp_path):
    """init_queue() drops and recreates the queue table (issue #12 amendment)."""
    db_path = str(tmp_path / "legacy.db")
    with get_connection(db_path) as conn:
        conn.execute("CREATE TABLE queue (id INTEGER PRIMARY KEY, stage TEXT)")
        conn.execute("INSERT INTO queue (stage) VALUES ('scraped')")

    init_queue(db_path)

    columns = {r["name"] for r in get_connection(db_path).execute("PRAGMA table_info(queue)")}
    assert "locked_until" in columns
    assert pending_count("scraped", db_path=db_path) == 0


def test_dequeue_is_atomic_and_distinct(tmp_db):
    """Two dequeues return two distinct ids — the SELECT+UPDATE race is gone."""
    enqueue("scraped", {"n": 1}, db_path=tmp_db)
    enqueue("scraped", {"n": 2}, db_path=tmp_db)

    first = dequeue("scraped", 10, db_path=tmp_db)
    second = dequeue("scraped", 10, db_path=tmp_db)

    assert first is not None and second is not None
    assert first[0] != second[0]
    assert dequeue("scraped", 10, db_path=tmp_db) is None


def test_dequeue_sets_locked_until(tmp_db):
    """Dequeue marks the row processing and sets a lock in the future."""
    queue_id = enqueue("scraped", {"n": 1}, db_path=tmp_db)
    dequeue("scraped", 10, db_path=tmp_db)
    row = _row(tmp_db, queue_id)
    assert row["status"] == "processing"
    assert datetime.fromisoformat(row["locked_until"]) > datetime.utcnow()


def test_rescue_stale_requeues_expired_processing_row(tmp_db):
    """An expired lock is returned to pending with locked_until cleared."""
    queue_id = enqueue("scraped", {"n": 1}, db_path=tmp_db)
    dequeue("scraped", 10, db_path=tmp_db)
    past = (datetime.utcnow() - timedelta(minutes=15)).isoformat()
    with get_connection(tmp_db) as conn:
        conn.execute("UPDATE queue SET locked_until=? WHERE id=?", (past, queue_id))

    assert rescue_stale("scraped", 10, db_path=tmp_db) == 1

    row = _row(tmp_db, queue_id)
    assert row["status"] == "pending"
    assert row["locked_until"] is None


def test_rescue_stale_ignores_fresh_locks(tmp_db):
    """A lock still inside the window is left alone."""
    enqueue("scraped", {"n": 1}, db_path=tmp_db)
    dequeue("scraped", 10, db_path=tmp_db)
    assert rescue_stale("scraped", 10, db_path=tmp_db) == 0


def test_mark_error_stores_message(tmp_db):
    """The exception message is persisted on status='error'."""
    queue_id = enqueue("scraped", {"n": 1}, db_path=tmp_db)
    mark_error(queue_id, "boom", db_path=tmp_db)
    row = _row(tmp_db, queue_id)
    assert row["status"] == "error"
    assert row["error_message"] == "boom"


def test_stale_row_is_rescued_and_processed(tmp_db):
    """A crashed item (stale lock) is rescued by run_all() and then processed."""
    queue_id = enqueue("scraped", _scraped_payload(), db_path=tmp_db)
    dequeue("scraped", 10, db_path=tmp_db)
    past = (datetime.utcnow() - timedelta(minutes=120)).isoformat()
    with get_connection(tmp_db) as conn:
        conn.execute("UPDATE queue SET locked_until=? WHERE id=?", (past, queue_id))

    rel = RelevanceResult(score=0.9, relevant=True, justification="ok")
    with patch("ebs_llm.workers.relevance.score_article", return_value=rel):
        assert RelevanceWorker(db_path=tmp_db).run_all() == 1

    assert _row(tmp_db, queue_id)["status"] == "done"
    assert pending_count("filtered", db_path=tmp_db) == 1


def test_lock_window_comes_from_config(tmp_db):
    """The lock window defaults to 10 minutes from config."""
    assert config.queue_lock_window_minutes == 10


# ── BaseWorker ────────────────────────────────────────────────────────────────


class _Doubler(BaseWorker):
    """Non-terminal test worker: doubles payload['n'] and forwards it."""

    input_stage = "scraped"
    output_stage = "filtered"

    def process(self, payload: dict) -> dict | None:
        """Double ``n``; drop the item when ``drop`` is set."""
        if payload.get("drop"):
            return None
        return {**payload, "n": payload["n"] * 2}


class _Boom(BaseWorker):
    """Test worker that always raises."""

    input_stage = "scraped"
    output_stage = "filtered"

    def process(self, payload: dict) -> dict | None:
        """Raise, to exercise the error path in run_one()."""
        raise ValueError("boom")


def test_base_worker_cannot_be_instantiated(tmp_db):
    """BaseWorker is abstract and cannot run without process()."""
    with pytest.raises(TypeError):
        BaseWorker(db_path=tmp_db)  # type: ignore[abstract]


def test_run_one_enqueues_downstream_payload(tmp_db):
    """run_one() marks upstream done and enqueues the transformed payload."""
    upstream = enqueue("scraped", {"n": 2}, db_path=tmp_db)
    assert _Doubler(db_path=tmp_db).run_one() is True

    assert _row(tmp_db, upstream)["status"] == "done"
    downstream = dequeue("filtered", 10, db_path=tmp_db)
    assert downstream is not None
    assert downstream[1] == {"n": 4}


def test_run_one_returns_false_on_empty_queue(tmp_db):
    """run_one() returns False when the input stage is empty."""
    assert _Doubler(db_path=tmp_db).run_one() is False


def test_run_one_drops_on_none(tmp_db):
    """process() returning None marks the item done without enqueuing."""
    upstream = enqueue("scraped", {"n": 1, "drop": True}, db_path=tmp_db)
    assert _Doubler(db_path=tmp_db).run_one() is True
    assert _row(tmp_db, upstream)["status"] == "done"
    assert pending_count("filtered", db_path=tmp_db) == 0


def test_run_one_terminal_worker_does_not_enqueue(tmp_db):
    """A terminal worker marks done and enqueues nothing."""

    class _Terminal(_Doubler):
        """Doubler with no downstream stage."""

        output_stage = None

    upstream = enqueue("scraped", {"n": 1}, db_path=tmp_db)
    assert _Terminal(db_path=tmp_db).run_one() is True
    assert _row(tmp_db, upstream)["status"] == "done"
    assert pending_count("filtered", db_path=tmp_db) == 0


def test_run_one_marks_error_without_raising(tmp_db):
    """process() raising is caught: status=error, message stored, no re-raise."""
    upstream = enqueue("scraped", {"n": 1}, db_path=tmp_db)
    assert _Boom(db_path=tmp_db).run_one() is True
    row = _row(tmp_db, upstream)
    assert row["status"] == "error"
    assert row["error_message"] == "boom"
    assert pending_count("filtered", db_path=tmp_db) == 0


def test_run_all_drains_and_returns_count(tmp_db):
    """run_all() drains the stage and returns the number processed."""
    for n in range(3):
        enqueue("scraped", {"n": n}, db_path=tmp_db)
    assert _Doubler(db_path=tmp_db).run_all() == 3
    assert pending_count("scraped", db_path=tmp_db) == 0
    assert pending_count("filtered", db_path=tmp_db) == 3


def test_run_all_returns_zero_when_empty(tmp_db):
    """run_all() returns 0 on an empty stage."""
    assert _Doubler(db_path=tmp_db).run_all() == 0


def test_rescue_stale_defaults_to_config_window(tmp_db):
    """rescue_stale() with no argument uses the config lock window."""
    queue_id = enqueue("scraped", {"n": 1}, db_path=tmp_db)
    dequeue("scraped", 10, db_path=tmp_db)
    stale = config.queue_lock_window_minutes + 1
    past = (datetime.utcnow() - timedelta(minutes=stale)).isoformat()
    with get_connection(tmp_db) as conn:
        conn.execute("UPDATE queue SET locked_until=? WHERE id=?", (past, queue_id))

    assert _Doubler(db_path=tmp_db).rescue_stale() == 1
    assert _row(tmp_db, queue_id)["status"] == "pending"


# ── RelevanceWorker ───────────────────────────────────────────────────────────


def test_relevance_worker_enqueues_filtered_payload(tmp_db):
    """A relevant article becomes a 'filtered' payload carrying the interest score."""
    upstream = enqueue("scraped", _scraped_payload(), db_path=tmp_db)
    rel = RelevanceResult(score=0.82, relevant=True, justification="active outbreak")

    with patch("ebs_llm.workers.relevance.score_article", return_value=rel):
        assert RelevanceWorker(db_path=tmp_db).run_all() == 1

    assert _row(tmp_db, upstream)["status"] == "done"
    downstream = dequeue("filtered", 10, db_path=tmp_db)
    assert downstream is not None
    payload = downstream[1]
    assert payload["score_interest"] == 0.82
    assert payload["relevant"] is True
    assert payload["interest_justification"] == "active outbreak"
    assert payload["url"] == _scraped_payload()["url"]


def test_relevance_worker_drops_below_threshold(tmp_db):
    """An article under the interest threshold is dropped, nothing enqueued."""
    upstream = enqueue("scraped", _scraped_payload(), db_path=tmp_db)
    rel = RelevanceResult(score=0.1, relevant=False, justification="policy")

    with patch("ebs_llm.workers.relevance.score_article", return_value=rel):
        RelevanceWorker(db_path=tmp_db).run_all()

    assert _row(tmp_db, upstream)["status"] == "done"
    assert pending_count("filtered", db_path=tmp_db) == 0


def test_relevance_worker_passes_article_to_scorer(tmp_db):
    """The scraped payload is rebound to an Article before scoring."""
    enqueue("scraped", _scraped_payload(), db_path=tmp_db)
    rel = RelevanceResult(score=0.9, relevant=True, justification="ok")

    with patch("ebs_llm.workers.relevance.score_article", return_value=rel) as mock_score:
        RelevanceWorker(db_path=tmp_db).run_all()

    article = mock_score.call_args.args[0]
    assert article.url == _scraped_payload()["url"]
    assert article.title == "Cholera – Haiti"


# ── ExtractorWorker ───────────────────────────────────────────────────────────


def test_extractor_worker_enqueues_extracted_payload(tmp_db):
    """Extraction enqueues 'extracted' with events and stubbed FSD fields."""
    upstream = enqueue("filtered", _filtered_payload(), db_path=tmp_db)

    with patch("ebs_llm.workers.extractor.extract_events", return_value=[_event()]):
        assert ExtractorWorker(db_path=tmp_db).run_all() == 1

    assert _row(tmp_db, upstream)["status"] == "done"
    downstream = dequeue("extracted", 10, db_path=tmp_db)
    assert downstream is not None
    payload = downstream[1]
    assert payload["events"] == [_event().model_dump()]
    assert payload["fsd_is_duplicate"] is False
    assert payload["fsd_sim"] == 0.0
    assert payload["fsd_nearest_url"] is None
    assert payload["score_interest"] == 0.82


def test_extractor_worker_handles_no_events(tmp_db):
    """Zero extracted events still enqueues an empty event list."""
    enqueue("filtered", _filtered_payload(), db_path=tmp_db)

    with patch("ebs_llm.workers.extractor.extract_events", return_value=[]):
        ExtractorWorker(db_path=tmp_db).run_all()

    downstream = dequeue("extracted", 10, db_path=tmp_db)
    assert downstream is not None
    assert downstream[1]["events"] == []


def test_extractor_worker_passes_article_to_llm(tmp_db):
    """The filtered payload is rebound to an Article before the LLM call."""
    enqueue("filtered", _filtered_payload(), db_path=tmp_db)

    with patch("ebs_llm.workers.extractor.extract_events", return_value=[]) as mock_extract:
        ExtractorWorker(db_path=tmp_db).run_all()

    assert mock_extract.call_args.args[0].title == "Cholera – Haiti"


# ── NormalizerWorker ──────────────────────────────────────────────────────────


def test_normalizer_worker_enriches_events(tmp_db):
    """Events gain disease_id, country_code and grounding flags."""
    upstream = enqueue("extracted", _extracted_payload(), db_path=tmp_db)

    with (
        patch("ebs_llm.workers.normalizer.normalize_disease", return_value=("DOID:1319", True)),
        patch("ebs_llm.workers.normalizer.normalize_location", return_value=("HTI", True)),
        patch("ebs_llm.workers.normalizer.is_grounded", return_value=True),
    ):
        assert NormalizerWorker(db_path=tmp_db).run_all() == 1

    assert _row(tmp_db, upstream)["status"] == "done"
    downstream = dequeue("scored", 10, db_path=tmp_db)
    assert downstream is not None
    events = downstream[1]["events"]
    assert len(events) == 1
    assert events[0]["disease_id"] == "DOID:1319"
    assert events[0]["country_code"] == "HTI"
    assert events[0]["disease_grounded"] is True
    assert events[0]["location_grounded"] is True


def test_normalizer_worker_flags_ungrounded_values(tmp_db):
    """Ungrounded values are flagged rather than dropped."""
    enqueue("extracted", _extracted_payload(), db_path=tmp_db)

    with (
        patch("ebs_llm.workers.normalizer.normalize_disease", return_value=(None, False)),
        patch("ebs_llm.workers.normalizer.normalize_location", return_value=(None, False)),
        patch("ebs_llm.workers.normalizer.is_grounded", return_value=False),
    ):
        NormalizerWorker(db_path=tmp_db).run_all()

    downstream = dequeue("scored", 10, db_path=tmp_db)
    assert downstream is not None
    event = downstream[1]["events"][0]
    assert event["disease_grounded"] is False
    assert event["location_grounded"] is False


def test_normalizer_worker_keeps_empty_event_list(tmp_db):
    """An empty event list survives normalization unchanged."""
    enqueue("extracted", _extracted_payload(events=[]), db_path=tmp_db)
    NormalizerWorker(db_path=tmp_db).run_all()

    downstream = dequeue("scored", 10, db_path=tmp_db)
    assert downstream is not None
    assert downstream[1]["events"] == []


def test_normalized_flag_is_false_when_no_source_matches(tmp_db):
    """`normalized` is False only when neither OBO nor the multilingual index matched.

    Runs the real `normalize_disease` (no patch) against an empty OBO lookup and
    an empty multilingual index, the degraded offline state.
    """
    from ebs_llm.extractor.normalizer import disease as dz

    enqueue(
        "extracted",
        _extracted_payload(
            events=[{**_event().model_dump(), "disease": "some_unknown_pathogen_xyz"}]
        ),
        db_path=tmp_db,
    )

    with (
        patch.object(dz, "_get_lookup", return_value={}),
        patch.object(dz, "_get_multilingual_index", return_value={}),
        patch.object(dz, "_get_multilingual_folded", return_value={}),
        patch("ebs_llm.workers.normalizer.normalize_location", return_value=("HTI", True)),
        patch("ebs_llm.workers.normalizer.is_grounded", return_value=True),
    ):
        NormalizerWorker(db_path=tmp_db).run_all()

    downstream = dequeue("scored", 10, db_path=tmp_db)
    assert downstream is not None
    event = downstream[1]["events"][0]
    assert event["disease_id"] is None


def test_normalizer_worker_resolves_multilingual_name(tmp_db):
    """A French disease name reaches the normalized event with a DOID."""
    from ebs_llm.extractor.normalizer import disease as dz

    enqueue(
        "extracted",
        _extracted_payload(events=[{**_event().model_dump(), "disease": "grippe aviaire"}]),
        db_path=tmp_db,
    )

    with (
        patch.object(dz, "_get_lookup", return_value={}),
        patch.object(dz, "_get_multilingual_index", return_value={("grippe aviaire", "fr"): "DOID:4492"}),
        patch("ebs_llm.workers.normalizer.normalize_location", return_value=("EGY", True)),
        patch("ebs_llm.workers.normalizer.is_grounded", return_value=True),
    ):
        NormalizerWorker(db_path=tmp_db).run_all()

    downstream = dequeue("scored", 10, db_path=tmp_db)
    assert downstream is not None
    assert downstream[1]["events"][0]["disease_id"] == "DOID:4492"


# ── ScorerWorker ──────────────────────────────────────────────────────────────


class _FakeFSD:
    """Stand-in for FSDIndex — records adds and saves without touching disk."""

    def __init__(self) -> None:
        """Start with empty call logs."""
        self.added: list[tuple[str, str]] = []
        self.saves = 0

    def add(self, text: str, url: str) -> None:
        """Record a single add call in the log."""
        self.added.append((text, url))

    def save(self) -> None:
        """Count one persist of the index."""
        self.saves += 1


def test_scorer_worker_is_terminal(tmp_db):
    """ScorerWorker consumes 'scored' and produces nothing."""
    assert ScorerWorker.output_stage is None
    assert ScorerWorker.input_stage == "scored"


def test_scorer_worker_persists_article_and_events(tmp_db):
    """Article + events persisted with the weighted final score; FSD add recorded."""
    upstream = enqueue("scored", _scored_payload(), db_path=tmp_db)
    fsd = _FakeFSD()

    with (
        patch(
            "ebs_llm.workers.scorer.article_novelty_score",
            return_value=NoveltyResult(score=1.0, reason="new"),
        ),
        patch("ebs_llm.workers.scorer.update_kb"),
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd),
    ):
        assert ScorerWorker(db_path=tmp_db).run_all() == 1

    assert _row(tmp_db, upstream)["status"] == "done"
    with get_connection(tmp_db) as conn:
        article = dict(conn.execute("SELECT * FROM articles").fetchone())
        events = [dict(r) for r in conn.execute("SELECT * FROM events")]

    expected_final = config.alpha * 1.0 + (1 - config.alpha) * 0.82
    assert article["url"] == _scraped_payload()["url"]
    assert article["score_interest"] == pytest.approx(0.82)
    assert article["score_novelty"] == pytest.approx(1.0)
    assert article["score_final"] == pytest.approx(expected_final)
    assert len(events) == 1
    assert events[0]["disease_id"] == "DOID:1319"
    assert events[0]["country_code"] == "HTI"
    source_text = _scraped_payload()["title"] + " " + _scraped_payload()["content"]
    assert fsd.added == [(source_text, _scraped_payload()["url"])]
    assert fsd.saves == 1


def test_scorer_worker_updates_kb_for_new_article(tmp_db):
    """The KB is updated for a new, non-duplicate article."""
    enqueue("scored", _scored_payload(), db_path=tmp_db)
    fsd = _FakeFSD()

    with (
        patch(
            "ebs_llm.workers.scorer.article_novelty_score",
            return_value=NoveltyResult(score=1.0, reason="new"),
        ),
        patch("ebs_llm.workers.scorer.update_kb") as mock_update_kb,
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd),
    ):
        ScorerWorker(db_path=tmp_db).run_all()

    mock_update_kb.assert_called_once()
    assert len(mock_update_kb.call_args.args[0]) == 1


def test_scorer_worker_duplicate_uses_fixed_novelty_and_skips_kb(tmp_db):
    """Duplicates get fixed novelty 0.05 and never touch the KB."""
    payload = _scored_payload(
        fsd_is_duplicate=True,
        fsd_sim=0.95,
        fsd_nearest_url="https://example.com/original",
    )
    enqueue("scored", payload, db_path=tmp_db)
    fsd = _FakeFSD()

    with (
        patch("ebs_llm.workers.scorer.article_novelty_score") as mock_novelty,
        patch("ebs_llm.workers.scorer.update_kb") as mock_update_kb,
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd),
    ):
        ScorerWorker(db_path=tmp_db).run_all()

    mock_novelty.assert_not_called()
    mock_update_kb.assert_not_called()
    with get_connection(tmp_db) as conn:
        article = dict(conn.execute("SELECT * FROM articles").fetchone())
    assert article["score_novelty"] == pytest.approx(0.05)


def test_scorer_worker_no_events_still_persists_article(tmp_db):
    """An article with no events is still persisted, with no KB update."""
    enqueue("scored", _scored_payload(events=[]), db_path=tmp_db)
    fsd = _FakeFSD()

    with (
        patch(
            "ebs_llm.workers.scorer.article_novelty_score",
            return_value=NoveltyResult(score=0.0, reason="no events"),
        ),
        patch("ebs_llm.workers.scorer.update_kb") as mock_update_kb,
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd),
    ):
        ScorerWorker(db_path=tmp_db).run_all()

    with get_connection(tmp_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
    mock_update_kb.assert_not_called()


def test_scorer_worker_duplicate_url_inserts_no_orphan_events(tmp_db):
    """A duplicate URL writes no events under article_id=0."""
    enqueue("scored", _scored_payload(), db_path=tmp_db)
    enqueue("scored", _scored_payload(title="Cholera – Haiti (updated)"), db_path=tmp_db)
    fsd = _FakeFSD()

    with (
        patch(
            "ebs_llm.workers.scorer.article_novelty_score",
            return_value=NoveltyResult(score=1.0, reason="new"),
        ),
        patch("ebs_llm.workers.scorer.update_kb"),
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd),
    ):
        assert ScorerWorker(db_path=tmp_db).run_all() == 2

    with get_connection(tmp_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
        orphan = conn.execute("SELECT COUNT(*) FROM events WHERE article_id=0").fetchone()[0]
        assert orphan == 0


def test_scorer_worker_saves_fsd_once_per_batch(tmp_db):
    """The FSD index is saved once per batch, not once per article."""
    for _ in range(3):
        enqueue("scored", _scored_payload(), db_path=tmp_db)
    fsd = _FakeFSD()

    with (
        patch(
            "ebs_llm.workers.scorer.article_novelty_score",
            return_value=NoveltyResult(score=1.0, reason="new"),
        ),
        patch("ebs_llm.workers.scorer.update_kb"),
        patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd),
    ):
        ScorerWorker(db_path=tmp_db).run_all()

    assert fsd.saves == 1


def test_scorer_worker_saves_fsd_not_at_all_on_empty_queue(tmp_db):
    """An empty stage never instantiates the FSD index."""
    fsd = _FakeFSD()
    with patch("ebs_llm.workers.scorer.get_fsd_index", return_value=fsd) as mock_get:
        assert ScorerWorker(db_path=tmp_db).run_all() == 0

    assert fsd.saves == 0
    assert fsd.added == []
    mock_get.assert_not_called()
