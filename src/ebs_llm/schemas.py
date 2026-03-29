"""Shared Pydantic models for the EBS-LLM pipeline."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# ── Article ───────────────────────────────────────────────────────────────────


class Article(BaseModel):
    """Raw article as returned by a scraper."""

    url: str
    source: str  # e.g. "who_don", "promed"
    title: str
    content: str
    lang: str = "en"
    scraped_at: datetime = Field(default_factory=datetime.utcnow)


class ScoredArticle(Article):
    """Article after the relevance filter."""

    score_interest: float
    relevant: bool
    interest_justification: str = ""


class FullyScoredArticle(ScoredArticle):
    """Article after full pipeline processing."""

    score_novelty: float
    score_final: float
    processed_at: datetime = Field(default_factory=datetime.utcnow)


# ── Epidemiological event ─────────────────────────────────────────────────────

EpiStatus = Literal["endemic", "epidemic_rising", "epidemic_falling", "sporadic", "unknown"]
Population = Literal["human", "animal", "vegetal", "unknown"]


class EpiEvent(BaseModel):
    """Structured epidemiological event extracted from an article (MVP fields).

    This is the schema the LLM sees — keep it free of post-processing fields.
    """

    disease: str = Field(description="Primary disease or pathogen (normalised, English)")
    location: str = Field(description="Country or region (normalised, English)")
    date_start: str = Field(
        description="Event start date, ISO 8601 (YYYY-MM-DD). Use article date if unknown."
    )
    population: Population = Field(default="human")
    epi_status: EpiStatus = Field(default="unknown")


class NormalizedEpiEvent(EpiEvent):
    """EpiEvent enriched with normalizer and grounding outputs (populated after extraction)."""

    disease_id: str | None = None
    country_code: str | None = None
    disease_grounded: bool = True
    location_grounded: bool = True


# ── Relevance filter output ───────────────────────────────────────────────────


class RelevanceResult(BaseModel):
    """Output of the LLM relevance filter."""

    score: float = Field(ge=0.0, le=1.0, description="Interest score in [0, 1]")
    relevant: bool
    justification: str


# ── Novelty scorer output ─────────────────────────────────────────────────────


class NoveltyResult(BaseModel):
    """Output of the novelty scorer for one event."""

    score: float = Field(ge=0.0, le=1.0, description="Novelty score in [0, 1]")
    reason: str  # human-readable explanation
