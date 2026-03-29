"""LLM-based relevance filter for epidemiological surveillance.

Scores an article on its interest for health surveillance (EBS):
does it describe an epidemiological event (pathogen, disease, outbreak)?

Output: RelevanceResult with score ∈ [0,1], relevant (bool), justification.
"""

import logging

import instructor
from openai import OpenAI

from ..config import config
from ..schemas import Article, RelevanceResult

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are an expert in epidemiological event-based surveillance (EBS).
Your task is to assess whether a news article is relevant for health surveillance.

An article is RELEVANT if it describes:
- The emergence, spread, or re-emergence of an infectious disease or pathogen
- An outbreak, epidemic, or unusual disease cluster in a specific location
- A change in the epidemiological status of a known disease (e.g. endemic → epidemic)
- A zoonotic spillover event or novel pathogen detection
- A seasonal or global situation report that contains active circulation data for specific
  countries or regions (e.g. "influenza activity is high in France and Germany this week")

An article is NOT RELEVANT if it is primarily about:
- Health policy, funding, or governance (without an active outbreak)
- Vaccine schedules, drug approvals (unless linked to an active event)
- Chronic non-infectious diseases
- Abstract epidemiological statistics with no active event or geographic specificity
  (e.g. "10-year trend analysis", "historical burden estimates")

Respond with a JSON object containing:
- "score": float in [0.0, 1.0] — confidence that the article is relevant for EBS
- "relevant": bool — true if score >= 0.5
- "justification": one sentence explaining the score
"""

_USER_TEMPLATE = """\
Title: {title}

Content:
{content}
"""


def _get_client() -> instructor.Instructor:
    """Build an instructor-wrapped OpenAI client pointed at the local Ollama instance.

    Returns:
        An ``instructor.Instructor`` client configured for JSON-mode structured output.
    """
    return instructor.from_openai(
        OpenAI(base_url=f"{config.ollama_host}/v1", api_key="ollama"),
        mode=instructor.Mode.JSON,
    )


def score_article(article: Article, client: instructor.Instructor | None = None) -> RelevanceResult:
    """Score a single article for EBS relevance.

    Args:
        article: The article to score.
        client: Optional pre-built instructor client (useful for batching / tests).

    Returns:
        RelevanceResult with score, relevant flag, and justification.
    """
    if client is None:
        client = _get_client()

    # Truncate content to avoid context overflow (keep first ~2000 chars)
    content = article.content[:2000]

    try:
        result: RelevanceResult = client.chat.completions.create(
            model=config.relevance_model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": _USER_TEMPLATE.format(
                        title=article.title,
                        content=content,
                    ),
                },
            ],
            response_model=RelevanceResult,
            max_retries=2,
            temperature=0,
        )
        logger.debug("Scored '%s': %.2f (%s)", article.title[:50], result.score, result.relevant)
        return result

    except Exception as e:
        logger.error("Failed to score article '%s': %s", article.title[:50], e)
        # Conservative fallback: keep the article (score = 0.5) to avoid false negatives
        return RelevanceResult(score=0.5, relevant=True, justification=f"Scoring failed: {e}")


def filter_articles(
    articles: list[Article],
    client: instructor.Instructor | None = None,
) -> list[tuple[Article, RelevanceResult]]:
    """Score a batch of articles and return all results (relevant or not).

    Caller decides what to do with articles below threshold.

    Args:
        articles: List of articles to score.
        client: Optional pre-built instructor client.

    Returns:
        List of (article, result) tuples, same order as input.
    """
    if client is None:
        client = _get_client()

    results = []
    for article in articles:
        result = score_article(article, client=client)
        results.append((article, result))
        status = "✓" if result.relevant else "✗"
        logger.info("%s [%.2f] %s", status, result.score, article.title[:60])

    return results
