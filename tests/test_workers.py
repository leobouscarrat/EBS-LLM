"""Tests for multi-stage workers (ADR-002).

All tests use the tmp_db fixture and mock LLM / normalizer calls.
No Ollama or network required.
"""

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from ebs_llm.db import get_connection, init_db
from ebs_llm.queue import (
    dequeue,
    enqueue,
    init_queue,
    mark_error,
    rescue_stale,
)
from ebs_llm.schemas import EpiEvent, NormalizedEpiEvent, NoveltyResult, RelevanceResult


# ── Helpers ──────────────────────────────────────────────────────────────────


def _scraped_payload(**overrides) -> dict:
    defaults = {
        "url": "https://who.int/test-article",
        "source": "who_don",
        "title": "Nipah virus - Bangladesh",
        "content": "Confirmed case of Nipah virus in Faridpur, Bangladesh.",
        "lang": "en",
        "scraped_at": datetime.utcnow().isoformat(),
    }
    return {**defaults, **overrides}


def _filtered_payload(**overrides) -> dict:
    base = _scraped_payload()
    base.update(
        {
            "score_interest": 0.9,
            "relevant": True,
            "interest_justification": "Nipah outbreak",
        }
    )
    base.update(overrides)
    return base


def _extracted_payload(**overrides) -> dict:
    base = _filtered_payload()
    base.update(
        {
            "events": [
                {
                    "disease": "Nipah virus",
                    "location": "Bangladesh",
                    "date_start": "2026-01-01",
                    "population": "human",
                    "epi_status": "sporadic",
                }
            ],
            "fsd_is_duplicate": False,
            "fsd_sim": 0.0,
            "fsd_nearest_url": None,
        }
    )
    base.update(overrides)
    return base


def _scored_payload(**overrides) -> dict:
    base = _extracted_payload()
    # Replace events with NormalizedEpiEvent dicts
    base["events"] = [
        {
            "disease": "Nipah virus",
            "location": "Bangladesh",
            "date_start": "2026-01-01",
            "population": "human",
            "epi_status": "sporadic",
            "disease_id": "DOID:0050175",
            "country_code": "BD",
            "disease_grounded": True,
            "location_grounded": True,
        }
    ]
    base.update(overrides)
    return base


# ── RelevanceWorker ──────────────────────────────────────────────────────────


class TestRelevanceWorker:
    """RelevanceWorker: 'scraped' -> 'filtered'."""

    @patch("ebs_llm.workers.relevance.score_article")
    def test_high_score_enqueues_filtered(self, mock_score, tmp_db):
        """High interest score produces a 'filtered' row downstream."""
        mock_score.return_value = RelevanceResult(
            score=0.9, relevant=True, justification="Nipah outbreak"
        )
        enqueue("scraped", _scraped_payload(), db_path=tmp_db)

        from ebs_llm.workers.relevance import RelevanceWorker

        w = RelevanceWorker(db_path=tmp_db)
        count = w.run_all()

        assert count == 1
        # Check downstream row exists at 'filtered' stage
        item = dequeue("filtered", db_path=tmp_db)
        assert item is not None
        _, payload = item
        assert payload["score_interest"] == 0.9
        assert payload["relevant"] is True

    @patch("ebs_llm.workers.relevance.score_article")
    def test_low_score_drops(self, mock_score, tmp_db):
        """Low interest score produces no downstream row (drop path)."""
        mock_score.return_value = RelevanceResult(
            score=0.1, relevant=False, justification="Policy article"
        )
        enqueue("scraped", _scraped_payload(), db_path=tmp_db)

        from ebs_llm.workers.relevance import RelevanceWorker

        w = RelevanceWorker(db_path=tmp_db)
        count = w.run_all()

        assert count == 1
        # No downstream row
        assert dequeue("filtered", db_path=tmp_db) is None
        # Upstream row is done
        with get_connection(tmp_db) as conn:
            row = conn.execute(
                "SELECT status FROM queue WHERE stage='scraped'"
            ).fetchone()
            assert row["status"] == "done"


# ── ExtractorWorker ──────────────────────────────────────────────────────────


class TestExtractorWorker:
    """ExtractorWorker: 'filtered' -> 'extracted'."""

    @patch("ebs_llm.workers.extractor.extract_events")
    def test_events_extracted_with_fsd_stub(self, mock_extract, tmp_db):
        """Events are extracted and FSD stub fields are present."""
        mock_extract.return_value = [
            EpiEvent(
                disease="Nipah virus",
                location="Bangladesh",
                date_start="2026-01-01",
                population="human",
                epi_status="sporadic",
            )
        ]
        enqueue("filtered", _filtered_payload(), db_path=tmp_db)

        from ebs_llm.workers.extractor import ExtractorWorker

        w = ExtractorWorker(db_path=tmp_db)
        count = w.run_all()

        assert count == 1
        item = dequeue("extracted", db_path=tmp_db)
        assert item is not None
        _, payload = item
        assert len(payload["events"]) == 1
        assert payload["fsd_is_duplicate"] is False
        assert payload["fsd_sim"] == 0.0
        assert payload["fsd_nearest_url"] is None


# ── NormalizerWorker ─────────────────────────────────────────────────────────


class TestNormalizerWorker:
    """NormalizerWorker: 'extracted' -> 'scored'."""

    @patch("ebs_llm.workers.normalizer.is_grounded", return_value=True)
    @patch("ebs_llm.workers.normalizer.normalize_location", return_value=("BD", True))
    @patch("ebs_llm.workers.normalizer.normalize_disease", return_value=("DOID:0050175", True))
    def test_normalized_events_in_scored(self, mock_disease, mock_loc, mock_ground, tmp_db):
        """NormalizedEpiEvent fields are present in scored payload."""
        enqueue("extracted", _extracted_payload(), db_path=tmp_db)

        from ebs_llm.workers.normalizer import NormalizerWorker

        w = NormalizerWorker(db_path=tmp_db)
        count = w.run_all()

        assert count == 1
        item = dequeue("scored", db_path=tmp_db)
        assert item is not None
        _, payload = item
        events = payload["events"]
        assert len(events) == 1
        assert events[0]["disease_id"] == "DOID:0050175"
        assert events[0]["country_code"] == "BD"
        assert events[0]["disease_grounded"] is True
        assert events[0]["location_grounded"] is True


# ── ScorerWorker ─────────────────────────────────────────────────────────────


class TestScorerWorker:
    """ScorerWorker: 'scored' -> terminal (DB persist)."""

    @patch("ebs_llm.workers.scorer.get_fsd_index")
    @patch("ebs_llm.workers.scorer.update_kb")
    @patch("ebs_llm.workers.scorer.article_novelty_score")
    def test_persists_to_db(self, mock_novelty, mock_update_kb, mock_fsd, tmp_db):
        """Articles and events tables are populated, queue item is done."""
        mock_novelty.return_value = NoveltyResult(score=0.8, reason="New event")
        enqueue("scored", _scored_payload(), db_path=tmp_db)

        from ebs_llm.workers.scorer import ScorerWorker

        w = ScorerWorker(db_path=tmp_db)
        count = w.run_all()

        assert count == 1
        # articles table has row
        with get_connection(tmp_db) as conn:
            article = conn.execute("SELECT * FROM articles").fetchone()
            assert article is not None
            assert article["url"] == "https://who.int/test-article"
            assert article["score_final"] is not None

            events = conn.execute("SELECT * FROM events").fetchall()
            assert len(events) == 1
            assert events[0]["disease"] == "Nipah virus"

        # Queue item is done
        with get_connection(tmp_db) as conn:
            row = conn.execute(
                "SELECT status FROM queue WHERE stage='scored'"
            ).fetchone()
            assert row["status"] == "done"

        # KB was updated
        mock_update_kb.assert_called_once()

    @patch("ebs_llm.workers.scorer.get_fsd_index")
    @patch("ebs_llm.workers.scorer.update_kb")
    @patch("ebs_llm.workers.scorer.article_novelty_score")
    def test_duplicate_uses_fixed_novelty(self, mock_novelty, mock_update_kb, mock_fsd, tmp_db):
        """FSD duplicate uses fixed novelty score of 0.05, KB not updated."""
        payload = _scored_payload(fsd_is_duplicate=True, fsd_sim=0.92, fsd_nearest_url="http://x")
        enqueue("scored", payload, db_path=tmp_db)

        from ebs_llm.workers.scorer import ScorerWorker

        w = ScorerWorker(db_path=tmp_db)
        w.run_all()

        # article_novelty_score should NOT be called for duplicates
        mock_novelty.assert_not_called()
        # KB should NOT be updated for duplicates
        mock_update_kb.assert_not_called()


# ── Queue utilities ──────────────────────────────────────────────────────────


class TestQueueUtilities:
    """Tests for rescue_stale and mark_error."""

    def test_rescue_stale(self, tmp_db):
        """Processing row with past locked_until gets rescued to pending."""
        enqueue("scraped", _scraped_payload(), db_path=tmp_db)
        # Simulate: dequeue the item (marks it processing)
        item = dequeue("scraped", db_path=tmp_db, lock_minutes=0)
        assert item is not None
        queue_id, _ = item

        # Manually set locked_until to the past
        past = (datetime.utcnow() - timedelta(minutes=30)).isoformat()
        with get_connection(tmp_db) as conn:
            conn.execute(
                "UPDATE queue SET locked_until=? WHERE id=?", (past, queue_id)
            )

        rescued = rescue_stale("scraped", timeout_minutes=10, db_path=tmp_db)
        assert rescued == 1

        # Item is now pending again
        with get_connection(tmp_db) as conn:
            row = conn.execute("SELECT status FROM queue WHERE id=?", (queue_id,)).fetchone()
            assert row["status"] == "pending"

    def test_mark_error_stores_message(self, tmp_db):
        """mark_error stores the error message in the error_message column."""
        enqueue("scraped", _scraped_payload(), db_path=tmp_db)
        item = dequeue("scraped", db_path=tmp_db)
        assert item is not None
        queue_id, _ = item

        mark_error(queue_id, message="Connection refused", db_path=tmp_db)

        with get_connection(tmp_db) as conn:
            row = conn.execute("SELECT * FROM queue WHERE id=?", (queue_id,)).fetchone()
            assert row["status"] == "error"
            assert row["error_message"] == "Connection refused"


class TestRunAllEmpty:
    """run_all() returns 0 on empty queue."""

    @patch("ebs_llm.workers.relevance.score_article")
    def test_run_all_empty_queue(self, mock_score, tmp_db):
        """run_all() returns 0 when there are no pending items."""
        from ebs_llm.workers.relevance import RelevanceWorker

        w = RelevanceWorker(db_path=tmp_db)
        assert w.run_all() == 0
        mock_score.assert_not_called()


class TestRunOneErrorHandling:
    """run_one() catches exceptions and marks items as error."""

    @patch("ebs_llm.workers.relevance.score_article", side_effect=RuntimeError("LLM timeout"))
    def test_process_exception_marks_error(self, mock_score, tmp_db):
        """When process() raises, run_one() marks the queue item as error with the message."""
        enqueue("scraped", _scraped_payload(), db_path=tmp_db)

        from ebs_llm.workers.relevance import RelevanceWorker

        w = RelevanceWorker(db_path=tmp_db)
        result = w.run_one()

        assert result is True  # an item was dequeued (not empty)

        with get_connection(tmp_db) as conn:
            row = conn.execute("SELECT status, error_message FROM queue WHERE stage='scraped'").fetchone()
            assert row["status"] == "error"
            assert "LLM timeout" in row["error_message"]

        # No downstream item was enqueued
        assert dequeue("filtered", db_path=tmp_db) is None
