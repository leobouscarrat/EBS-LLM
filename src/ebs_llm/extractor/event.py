"""LLM-based epidemiological event extractor.

Given a relevant article, extracts structured EpiEvent(s):
disease, location, date_start, population, epi_status.

Uses instructor + Pydantic for guaranteed structured output.
"""

import logging
from typing import Annotated

import instructor
from openai import OpenAI
from pydantic import BaseModel, Field

from ..config import config
from ..schemas import Article, EpiEvent

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are an expert epidemiologist specialising in event-based surveillance (EBS).

Extract ALL epidemiological events described in the article.
An event is a distinct combination of (disease, location, epi_status).

Rules:
- disease: canonical English name of the pathogen or disease (e.g. "Nipah virus", "dengue", "mpox")
- location: ISO country name ONLY (e.g. "France", "Democratic Republic of the Congo", "Bangladesh").
  If only a city or sub-national region is mentioned, infer the country (e.g. "West Bengal" → "India").
  Never use city names, province names, or multi-country zones ("Africa", "Americas", "global") as location.
- date_start: earliest date mentioned for this event in ISO 8601 format (YYYY-MM-DD);
  use the article publication date if no event date is specified
- population: "human", "animal", "vegetal", or "unknown"
- epi_status:
    "sporadic"          — isolated case(s), no sustained transmission
    "epidemic_rising"   — active outbreak, case count increasing
    "epidemic_falling"  — outbreak under control, case count decreasing
    "endemic"           — disease is regularly present in that location
    "unknown"           — insufficient information

IMPORTANT: If the article mentions multiple countries, create ONE event per country.
Example: "Rift Valley fever in Mauritania and Senegal" → two events, one with location="Mauritania", one with location="Senegal".
If the article is not about an infectious disease event, return an empty list.
"""

_USER_TEMPLATE = """\
Article title: {title}
Publication date: {date}

Content:
{content}
"""


class ExtractionResult(BaseModel):
    """Wrapper model used by instructor to guarantee a structured list of events."""

    events: Annotated[
        list[EpiEvent],
        Field(description="List of extracted epidemiological events (may be empty)"),
    ]


def _get_client() -> instructor.Instructor:
    """Build an instructor-wrapped OpenAI client pointed at the local Ollama instance.

    Returns:
        An ``instructor.Instructor`` client configured for JSON-mode structured output.
    """
    return instructor.from_openai(
        OpenAI(base_url=f"{config.ollama_host}/v1", api_key="ollama"),
        mode=instructor.Mode.JSON,
    )


def extract_events(article: Article, client: instructor.Instructor | None = None) -> list[EpiEvent]:
    """Extract epidemiological events from a (relevant) article.

    Args:
        article: The article to process.
        client: Optional pre-built instructor client.

    Returns:
        List of EpiEvent objects (empty if none found).
    """
    if client is None:
        client = _get_client()

    content = article.content[:3000]
    pub_date = article.scraped_at.strftime("%Y-%m-%d")

    try:
        result: ExtractionResult = client.chat.completions.create(
            model=config.extraction_model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": _USER_TEMPLATE.format(
                        title=article.title,
                        date=pub_date,
                        content=content,
                    ),
                },
            ],
            response_model=ExtractionResult,
            max_retries=2,
            temperature=0,
        )
        events = result.events
        logger.info("Extracted %d event(s) from '%s'", len(events), article.title[:50])
        for e in events:
            logger.debug("  → %s | %s | %s | %s", e.disease, e.location, e.epi_status, e.date_start)
        return events

    except Exception as e:
        logger.error("Extraction failed for '%s': %s", article.title[:50], e)
        return []
