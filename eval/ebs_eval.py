"""Evaluation notebook for the EBS-LLM relevance filter.

Measures precision / recall / F1 of the LLM-based relevance scorer using:
- Positives: recent WHO DON articles (known EBS-relevant)
- Negatives: Wikipedia articles on non-infectious health topics

Texts and LLM scores are cached as TSV files in eval/data/ to avoid re-fetching.

Run with:
    uv run marimo edit eval/ebs_eval.py
"""

import marimo

__generated_with = "0.21.1"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo

    return (mo,)


@app.cell
def _(mo):
    mo.md("""
    # EBS-LLM — Relevance Filter Evaluation

    Evaluates `score_article()` on a labelled set of health articles:

    - **Positives** (label=1): recent WHO Disease Outbreak News — all EBS-relevant by definition
    - **Negatives** (label=0): Wikipedia articles on chronic diseases, health policy, nutrition — not EBS-relevant

    Texts and LLM scores are cached as TSV in `eval/data/` (TSV avoids comma issues in article text).
    """)
    return


# ── 1. Imports ─────────────────────────────────────────────────────────────────

@app.cell
def _():
    import logging
    import sys
    import time
    from datetime import datetime, timezone
    from pathlib import Path
    from urllib.parse import unquote

    import httpx
    import pandas as pd

    sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

    from ebs_llm.schemas import Article
    from ebs_llm.relevance.filter import score_article
    from ebs_llm.scraper.who_don import fetch_recent

    logging.basicConfig(level=logging.WARNING)

    DATA_DIR = Path(__file__).parent / "data"
    SCORE_CACHE = DATA_DIR / "scores_cache.tsv"
    TEXT_CACHE = DATA_DIR / "article_texts.tsv"

    print("Imports OK")
    return (
        Article,
        DATA_DIR,
        SCORE_CACHE,
        TEXT_CACHE,
        datetime,
        fetch_recent,
        httpx,
        pd,
        score_article,
        time,
        timezone,
        unquote,
    )


# ── 2. Positive examples — WHO DON articles ────────────────────────────────────

@app.cell
def _(TEXT_CACHE, fetch_recent, pd):
    """Fetch recent WHO DON articles via our scraper. Cache texts to TSV."""

    _N_POSITIVES = 50

    if TEXT_CACHE.exists():
        _text_df = pd.read_csv(TEXT_CACHE, sep="\t")
        _positives_cached = _text_df[_text_df["label"] == 1]
    else:
        _positives_cached = pd.DataFrame()

    if len(_positives_cached) >= _N_POSITIVES:
        positives_df = _positives_cached.head(_N_POSITIVES)
        print(f"Loaded {len(positives_df)} positives from cache")
    else:
        print(f"Fetching up to {_N_POSITIVES} WHO DON articles...")
        _articles = fetch_recent(n=_N_POSITIVES)
        positives_df = pd.DataFrame([{
            "id": a.url,
            "url": a.url,
            "title": a.title,
            "content": a.content,
            "scraped_at": a.scraped_at.isoformat(),
            "label": 1,
            "source": "who_don",
        } for a in _articles])
        print(f"Fetched {len(positives_df)} WHO DON articles")

    positives_df[["title", "label"]].head(5)
    return (positives_df,)


# ── 3. Negative examples — Wikipedia non-EBS health articles ──────────────────

@app.cell
def _(TEXT_CACHE, httpx, pd, time, unquote):
    """Fetch Wikipedia articles on non-EBS topics via the MediaWiki API.

    Wikipedia returns plain text via the API — no JS rendering or HTML stripping needed.
    URLs are stable (no date in path). Slugs are URL-decoded before querying the API.
    """

    _NEGATIVE_URLS = [
        # Chronic / non-infectious diseases
        ("Wikipedia: Diabetes", "https://en.wikipedia.org/wiki/Diabetes"),
        ("Wikipedia: Cardiovascular disease", "https://en.wikipedia.org/wiki/Cardiovascular_disease"),
        ("Wikipedia: Cancer", "https://en.wikipedia.org/wiki/Cancer"),
        ("Wikipedia: Obesity", "https://en.wikipedia.org/wiki/Obesity"),
        ("Wikipedia: Tobacco smoking", "https://en.wikipedia.org/wiki/Tobacco_smoking"),
        ("Wikipedia: Mental disorder", "https://en.wikipedia.org/wiki/Mental_disorder"),
        ("Wikipedia: Alzheimer's disease", "https://en.wikipedia.org/wiki/Alzheimer%27s_disease"),
        ("Wikipedia: Stroke", "https://en.wikipedia.org/wiki/Stroke"),
        ("Wikipedia: Asthma", "https://en.wikipedia.org/wiki/Asthma"),
        ("Wikipedia: Chronic kidney disease", "https://en.wikipedia.org/wiki/Chronic_kidney_disease"),
        # Health policy / systems
        ("Wikipedia: Universal health care", "https://en.wikipedia.org/wiki/Universal_health_care"),
        ("Wikipedia: Health insurance", "https://en.wikipedia.org/wiki/Health_insurance"),
        ("Wikipedia: Vaccination schedule", "https://en.wikipedia.org/wiki/Vaccination_schedule"),
        ("Wikipedia: Antimicrobial resistance", "https://en.wikipedia.org/wiki/Antimicrobial_resistance"),
        ("Wikipedia: Global health", "https://en.wikipedia.org/wiki/Global_health"),
        # Nutrition / environment (non-infectious)
        ("Wikipedia: Malnutrition", "https://en.wikipedia.org/wiki/Malnutrition"),
        ("Wikipedia: Air pollution", "https://en.wikipedia.org/wiki/Air_pollution"),
        ("Wikipedia: Drinking water", "https://en.wikipedia.org/wiki/Drinking_water"),
        ("Wikipedia: Food safety", "https://en.wikipedia.org/wiki/Food_safety"),
        ("Wikipedia: Road traffic injury", "https://en.wikipedia.org/wiki/Road_traffic_injury"),
    ]

    def _fetch_wikipedia(slug: str, client: httpx.Client) -> str:
        try:
            r = client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query", "titles": unquote(slug), "prop": "extracts",
                    "explaintext": "1", "exintro": "0", "format": "json",
                },
                timeout=20,
            )
            pages = r.json().get("query", {}).get("pages", {})
            return next(iter(pages.values())).get("extract", "")[:4000]
        except Exception as _e:
            return f"FETCH_ERROR: {_e}"

    if TEXT_CACHE.exists():
        _text_df = pd.read_csv(TEXT_CACHE, sep="\t")
        _negatives_cached = _text_df[_text_df["label"] == 0]
    else:
        _negatives_cached = pd.DataFrame()

    if len(_negatives_cached) >= len(_NEGATIVE_URLS):
        negatives_df = _negatives_cached
        print(f"Loaded {len(negatives_df)} negatives from cache")
    else:
        print(f"Fetching {len(_NEGATIVE_URLS)} negatives via Wikipedia API...")
        _rows = []
        _headers = {"User-Agent": "EBS-LLM-eval/1.0 (research; https://github.com/leobouscarrat/EBS-LLM)"}
        with httpx.Client(headers=_headers) as _client:
            for _title, _url in _NEGATIVE_URLS:
                _slug = _url.split("/wiki/")[-1]
                _text = _fetch_wikipedia(_slug, _client)
                _rows.append({
                    "id": _url, "url": _url, "title": _title,
                    "content": _text, "scraped_at": "", "label": 0, "source": "wikipedia",
                })
                time.sleep(0.2)
        negatives_df = pd.DataFrame(_rows)
        print(f"Fetched {len(negatives_df)} negatives")

    negatives_df[["title", "label"]].head(5)
    return (negatives_df,)


# ── 4. Build combined dataset + persist text cache ────────────────────────────

@app.cell
def _(TEXT_CACHE, negatives_df, pd, positives_df):
    dataset = pd.concat([positives_df, negatives_df], ignore_index=True)
    dataset.to_csv(TEXT_CACHE, sep="\t", index=False)

    print(f"Dataset: {len(dataset)} articles  |  positives={dataset['label'].sum()}  negatives={(dataset['label']==0).sum()}")
    dataset[["title", "label", "source"]].head(5)
    return (dataset,)


# ── 5. LLM scoring (cached) ────────────────────────────────────────────────────

@app.cell
def _(Article, SCORE_CACHE, dataset, datetime, pd, score_article, timezone):
    """Run relevance filter on all articles, caching results to TSV."""

    if SCORE_CACHE.exists():
        _score_df = pd.read_csv(SCORE_CACHE, sep="\t", index_col="id")
        _scored_ids = set(_score_df.index.tolist())
    else:
        _score_df = pd.DataFrame(
            columns=["id", "score", "relevant", "justification"]
        ).set_index("id")
        _scored_ids = set()

    _to_score = dataset[~dataset["id"].isin(_scored_ids)].to_dict("records")
    print(f"Already scored: {len(_scored_ids)} | To score: {len(_to_score)}")

    if _to_score:
        _new_scores = []
        for _i, row in enumerate(_to_score):
            if not row.get("content") or str(row["content"]).startswith("FETCH_ERROR"):
                _new_scores.append({
                    "id": row["id"], "score": float("nan"),
                    "relevant": False, "justification": "no content",
                })
                continue

            _article = Article(
                url=row["url"],
                source=row["source"],
                title=row["title"],
                content=str(row["content"]),
                lang="en",
                scraped_at=datetime.now(timezone.utc),
            )
            _result = score_article(_article)
            _new_scores.append({
                "id": row["id"], "score": _result.score,
                "relevant": _result.relevant, "justification": _result.justification,
            })

            if (_i + 1) % 10 == 0:
                print(f"  Scored {_i+1}/{len(_to_score)}...")

        _new_df = pd.DataFrame(_new_scores).set_index("id")
        _score_df = pd.concat([_score_df, _new_df])
        _score_df.to_csv(SCORE_CACHE, sep="\t")
        print(f"Saved {len(_score_df)} scores to cache")

    scores = _score_df.copy()
    scores["score"] = pd.to_numeric(scores["score"], errors="coerce")
    print(f"Score cache: {len(scores)} articles")
    scores.head(3)
    return (scores,)


# ── 6. Merge scores with labels ───────────────────────────────────────────────

@app.cell
def _(dataset, pd, scores):
    eval_df = dataset.merge(
        scores[["score", "relevant", "justification"]].reset_index(),
        on="id",
        how="inner",
    ).dropna(subset=["score"])

    print(f"Evaluation set: {len(eval_df)} articles")
    print(eval_df.groupby("label")["score"].describe().round(3).to_string())
    eval_df[["title", "label", "score"]].head(5)
    return (eval_df,)


# ── 7. Score distribution plot ────────────────────────────────────────────────

@app.cell
def _(eval_df, mo):
    import altair as alt

    _chart = (
        alt.Chart(eval_df)
        .mark_bar(opacity=0.7, binSpacing=2)
        .encode(
            x=alt.X("score:Q", bin=alt.Bin(step=0.05), title="Relevance score"),
            y=alt.Y("count():Q", title="Number of articles"),
            color=alt.Color(
                "label:N",
                scale=alt.Scale(domain=[0, 1], range=["#e15759", "#4e79a7"]),
                legend=alt.Legend(
                    title="Label",
                    labelExpr="datum.value == 1 ? 'Positive (EBS)' : 'Negative'",
                ),
            ),
        )
        .properties(title="Score distribution by label", width=600, height=300)
    )
    mo.ui.altair_chart(_chart)
    return (alt,)


# ── 8. Metrics at various thresholds ─────────────────────────────────────────

@app.cell
def _(eval_df, pd):
    def _m(df, t):
        y_pred = (df["score"] >= t).astype(int)
        y_true = df["label"]
        tp = ((y_pred == 1) & (y_true == 1)).sum()
        fp = ((y_pred == 1) & (y_true == 0)).sum()
        fn = ((y_pred == 0) & (y_true == 1)).sum()
        tn = ((y_pred == 0) & (y_true == 0)).sum()
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
        return {"threshold": t, "precision": round(p, 3), "recall": round(r, 3),
                "f1": round(f1, 3), "tp": tp, "fp": fp, "fn": fn, "tn": tn}

    metrics_df = pd.DataFrame([_m(eval_df, t) for t in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]])
    metrics_df
    return (metrics_df,)


# ── 9. Precision-Recall curve ─────────────────────────────────────────────────

@app.cell
def _(alt, eval_df, mo, pd):
    import numpy as _np

    _rows = []
    for _t in _np.arange(0.0, 1.01, 0.01):
        _yp = (eval_df["score"] >= _t).astype(int)
        _yt = eval_df["label"]
        _tp = ((_yp == 1) & (_yt == 1)).sum()
        _fp = ((_yp == 1) & (_yt == 0)).sum()
        _fn = ((_yp == 0) & (_yt == 1)).sum()
        _p = _tp / (_tp + _fp) if (_tp + _fp) > 0 else 1.0
        _r = _tp / (_tp + _fn) if (_tp + _fn) > 0 else 0.0
        _rows.append({"threshold": round(float(_t), 2), "precision": _p, "recall": _r})

    _pr_df = pd.DataFrame(_rows)
    _pr_chart = (
        alt.Chart(_pr_df)
        .mark_line()
        .encode(
            x=alt.X("recall:Q", scale=alt.Scale(domain=[0, 1])),
            y=alt.Y("precision:Q", scale=alt.Scale(domain=[0, 1])),
            tooltip=["threshold", "precision", "recall"],
        )
        .properties(title="Precision-Recall curve", width=400, height=350)
    )
    mo.ui.altair_chart(_pr_chart)
    return


# ── 10. False negatives (missed positives) ────────────────────────────────────

@app.cell
def _(eval_df):
    fn_df = eval_df[(eval_df["label"] == 1) & (eval_df["score"] < 0.5)][
        ["title", "score", "justification"]
    ].sort_values("score")
    print(f"False negatives (threshold=0.5): {len(fn_df)}")
    fn_df
    return (fn_df,)


# ── 11. False positives (negatives scored high) ───────────────────────────────

@app.cell
def _(eval_df):
    fp_df = eval_df[(eval_df["label"] == 0) & (eval_df["score"] >= 0.5)][
        ["title", "score", "justification"]
    ].sort_values("score", ascending=False)
    print(f"False positives (threshold=0.5): {len(fp_df)}")
    fp_df
    return (fp_df,)


if __name__ == "__main__":
    app.run()
