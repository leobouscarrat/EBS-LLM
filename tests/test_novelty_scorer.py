"""Tests for the novelty scorer and KB logic."""

from datetime import datetime, timedelta, timezone

import pytest

from ebs_llm.db import init_db
from ebs_llm.schemas import EpiEvent
from ebs_llm.novelty.scorer import (
    article_novelty_score,
    final_score,
    score_event,
    update_kb,
)
from ebs_llm.queue import init_queue


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "test.db")
    init_db(path)
    init_queue(path)
    return path


def make_event(**kwargs) -> EpiEvent:
    defaults = dict(disease="Nipah virus", location="Bangladesh", date_start="2026-02-01",
                    population="human", epi_status="sporadic")
    return EpiEvent(**(defaults | kwargs))


# ── score_event ───────────────────────────────────────────────────────────────


def test_new_event_scores_1(db):
    result = score_event(make_event(), db_path=db)
    assert result.score == pytest.approx(1.0)
    assert "not seen before" in result.reason


def test_known_same_status_scores_low(db):
    event = make_event()
    update_kb([event], db_path=db)
    result = score_event(event, db_path=db)
    assert result.score == pytest.approx(0.1)


def test_status_change_scores_0_8(db):
    update_kb([make_event(epi_status="sporadic")], db_path=db)
    result = score_event(make_event(epi_status="epidemic_rising"), db_path=db)
    assert result.score == pytest.approx(0.8)
    assert "epi_status changed" in result.reason


def test_expired_arc_scores_0_9(db, monkeypatch):
    """An arc older than expiry_days should score 0.9 (re-emergence)."""
    import ebs_llm.novelty.scorer as scorer_mod
    from ebs_llm.db import get_connection

    event = make_event()
    update_kb([event], db_path=db)

    # Backdate last_seen to > 180 days ago
    old_date = (datetime.utcnow() - timedelta(days=200)).isoformat()
    with get_connection(db) as conn:
        conn.execute("UPDATE kb_edges SET last_seen=?", (old_date,))

    result = score_event(event, db_path=db)
    assert result.score == pytest.approx(0.9)
    assert "expiry" in result.reason


def test_unknown_epi_status_does_not_trigger_change(db):
    """epi_status='unknown' should not count as a status change."""
    update_kb([make_event(epi_status="sporadic")], db_path=db)
    result = score_event(make_event(epi_status="unknown"), db_path=db)
    assert result.score == pytest.approx(0.1)


# ── article_novelty_score ─────────────────────────────────────────────────────


def test_no_events_scores_zero(db):
    result = article_novelty_score([], db_path=db)
    assert result.score == pytest.approx(0.0)


def test_max_event_score_used(db):
    """Article score = max event score."""
    events = [
        make_event(disease="dengue", location="Brazil"),   # new → 1.0
        make_event(disease="Nipah virus", location="Bangladesh"),  # new → 1.0
    ]
    update_kb([events[1]], db_path=db)  # pre-load Nipah/Bangladesh
    # After update: dengue/Brazil = new (1.0), Nipah/Bangladesh = known (0.1)
    result = article_novelty_score(events, db_path=db)
    assert result.score == pytest.approx(1.0)


# ── final_score ───────────────────────────────────────────────────────────────


def test_final_score_weighted():
    # α=0.65: 0.65*1.0 + 0.35*0.8 = 0.65 + 0.28 = 0.93
    assert final_score(score_interest=0.8, score_novelty=1.0) == pytest.approx(0.93)


def test_final_score_low_interest():
    # α=0.65: 0.65*0.0 + 0.35*0.2 = 0.07
    assert final_score(score_interest=0.2, score_novelty=0.0) == pytest.approx(0.07)
