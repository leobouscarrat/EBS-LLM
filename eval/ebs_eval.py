"""Evaluation notebook for the EBS-LLM relevance filter.

Measures precision / recall / F1 of the LLM-based relevance scorer using:
- Positives: recent WHO DON articles (known EBS-relevant)
- Negatives: curated non-EBS WHO health pages (policy, statistics, guidelines)

LLM scores are cached to eval/data/scores_cache.csv to avoid re-running Ollama.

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
    - **Negatives** (label=0): WHO health pages on policy, statistics, guidelines — not EBS-relevant

    LLM scores are cached in `eval/data/scores_cache.csv`.
    """)
    return


@app.cell
def _():
    import logging
    import sys
    import time
    from datetime import datetime, timezone
    from pathlib import Path

    import httpx
    import pandas as pd

    sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

    from ebs_llm.models import Article
    from ebs_llm.relevance.filter import score_article
    from ebs_llm.scraper.who_don import fetch_recent

    logging.basicConfig(level=logging.WARNING)

    DATA_DIR = Path(__file__).parent / "data"
    SCORE_CACHE = DATA_DIR / "scores_cache.csv"
    TEXT_CACHE = DATA_DIR / "article_texts.csv"

    print("Imports OK")
    return (
        Article,
        SCORE_CACHE,
        TEXT_CACHE,
        datetime,
        fetch_recent,
        httpx,
        pd,
        score_article,
        time,
        timezone,
    )


@app.cell
def _(TEXT_CACHE, fetch_recent, pd):
    """Fetch recent WHO DON articles via our scraper. Cache texts to CSV."""

    _N_POSITIVES = 50  # how many DON articles to fetch

    # Load text cache
    if TEXT_CACHE.exists():
        _text_df = pd.read_csv(TEXT_CACHE)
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


@app.cell
def _(TEXT_CACHE, httpx, pd, time):
    """Fetch curated non-EBS health pages as negatives. Cache to CSV."""
    import re as _re

    # WHO pages that are definitively NOT EBS-relevant:
    # health policy, statistical reports, guidelines, funding news
    _NEGATIVE_URLS = [
        # Global health statistics / reports
        ("WHO World Health Statistics 2023", "https://www.who.int/news/item/19-05-2023-world-health-statistics-2023"),
        ("WHO Global TB Report 2023", "https://www.who.int/news/item/07-11-2023-who-releases-2023-global-tuberculosis-report"),
        ("WHO Mental Health Report 2022", "https://www.who.int/news/item/17-06-2022-who-highlights-urgent-need-to-transform-mental-health-and-mental-health-care"),
        ("WHO Immunization coverage 2022", "https://www.who.int/news/item/15-07-2022-covid-19-pandemic-fuels-largest-continued-backslide-in-vaccinations-in-three-decades"),
        ("WHO Global NCD report", "https://www.who.int/news/item/22-09-2023-new-who-report-highlights-significant-surge-in-access-to-essential-noncommunicable-disease-medicines"),
        # Health policy / governance
        ("WHO IHR amendment 2024", "https://www.who.int/news/item/01-06-2024-world-health-assembly-agrees-on-targeted-amendments-to-international-health-regulations"),
        ("WHO 75th anniversary", "https://www.who.int/news/item/07-04-2023-who-marks-75-years-of-improving-health-around-the-world"),
        ("WHO budget 2024-2025", "https://www.who.int/news/item/27-05-2022-world-health-assembly-approves-who-programme-budget-2022-2023"),
        ("WHO director election", "https://www.who.int/news/item/24-05-2022-dr-tedros-adhanom-ghebreyesus-re-elected-as-who-director-general"),
        # Guidelines / drug approvals (not linked to active outbreak)
        ("WHO prequalification insulin", "https://www.who.int/news/item/25-10-2021-who-prequalifies-first-ever-biosimilar-insulin"),
        ("WHO updated HIV guidelines", "https://www.who.int/news/item/16-07-2021-who-updates-hiv-guidelines-to-support-better-health-outcomes-for-people-living-with-hiv"),
        ("WHO salt reduction guide", "https://www.who.int/news/item/05-05-2023-who-releases-first-global-report-on-sodium-intake-reduction"),
        ("WHO air quality guidelines 2021", "https://www.who.int/news/item/22-09-2021-new-who-global-air-quality-guidelines-aim-to-save-millions-of-lives"),
        # Chronic disease / non-infectious
        ("WHO cancer report 2024", "https://www.who.int/news/item/01-02-2024-global-cancer-burden-growing-amidst-mounting-need-for-services"),
        ("WHO tobacco kills 2023", "https://www.who.int/news/item/31-05-2023-who-highlights-huge-potential-to-save-lives-from-tobacco"),
        ("WHO obesity trends", "https://www.who.int/news/item/01-03-2024-more-than-1-billion-people-globally-are-now-obese-with-rates-quadrupling-in-adults"),
        ("WHO diabetes report", "https://www.who.int/news/item/14-11-2023-who-report-finds-that-diabetes-is-on-the-rise"),
        # Funding / partnerships
        ("WHO GAVI replenishment", "https://www.who.int/news/item/24-01-2024-gavi-the-vaccine-alliance-secures-usd-9-billion"),
        ("WHO ACT-A funding gap", "https://www.who.int/news/item/26-01-2022-massive-funding-gap-threatens-global-covid-19-response"),
        ("WHO global fund results", "https://www.who.int/news/item/07-09-2023-new-global-fund-results-report-shows-continued-progress-fighting-aids-tuberculosis-and-malaria"),
    ]

    def _strip_html(html: str) -> str:
        text = _re.sub(r"<[^>]+>", " ", html)
        return _re.sub(r"\s+", " ", text).strip()[:4000]

    if TEXT_CACHE.exists():
        _text_df = pd.read_csv(TEXT_CACHE)
        _negatives_cached = _text_df[_text_df["label"] == 0]
    else:
        _negatives_cached = pd.DataFrame()

    if len(_negatives_cached) >= len(_NEGATIVE_URLS):
        negatives_df = _negatives_cached
        print(f"Loaded {len(negatives_df)} negatives from cache")
    else:
        print(f"Fetching {len(_NEGATIVE_URLS)} negative examples...")
        _rows = []
        with httpx.Client() as _client:
            for _title, _url in _NEGATIVE_URLS:
                try:
                    _r = _client.get(_url, timeout=20, follow_redirects=True)
                    _text = _strip_html(_r.text) if _r.status_code == 200 else f"HTTP_{_r.status_code}"
                except Exception as _e:
                    _text = f"FETCH_ERROR: {_e}"
                _rows.append({"id": _url, "url": _url, "title": _title,
                               "content": _text, "scraped_at": "", "label": 0, "source": "who_news"})
                time.sleep(0.3)
        negatives_df = pd.DataFrame(_rows)
        print(f"Fetched {len(negatives_df)} negatives")

    negatives_df[["title", "label"]].head(5)
    return (negatives_df,)


@app.cell
def _(TEXT_CACHE, negatives_df, pd, positives_df):
    dataset = pd.concat([positives_df, negatives_df], ignore_index=True)

    # Persist text cache
    dataset.to_csv(TEXT_CACHE, index=False)

    print(f"Dataset: {len(dataset)} articles  |  positives={dataset['label'].sum()}  negatives={(dataset['label']==0).sum()}")
    dataset[["title", "label", "source"]].head(5)
    return (dataset,)


@app.cell
def _(Article, SCORE_CACHE, dataset, datetime, pd, score_article, timezone):
    """Run relevance filter on all articles, caching results to CSV."""

    if SCORE_CACHE.exists():
        _score_df = pd.read_csv(SCORE_CACHE, index_col="id")
        _scored_ids = set(_score_df.index.tolist())
    else:
        _score_df = pd.DataFrame(columns=["id", "score", "relevant", "justification"]).set_index("id")
        _scored_ids = set()

    _to_score = dataset[~dataset["id"].isin(_scored_ids)].to_dict("records")
    print(f"Already scored: {len(_scored_ids)} | To score: {len(_to_score)}")

    if _to_score:
        _new_scores = []
        for _i, row in enumerate(_to_score):
            if not row.get("content") or str(row["content"]).startswith("FETCH_ERROR"):
                _new_scores.append({"id": row["id"], "score": float("nan"),
                                    "relevant": False, "justification": "no content"})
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
            _new_scores.append({"id": row["id"], "score": _result.score,
                                 "relevant": _result.relevant, "justification": _result.justification})

            if (_i + 1) % 10 == 0:
                print(f"  Scored {_i+1}/{len(_to_score)}...")

        _new_df = pd.DataFrame(_new_scores).set_index("id")
        _score_df = pd.concat([_score_df, _new_df])
        _score_df.to_csv(SCORE_CACHE)
        print(f"Saved {len(_score_df)} scores to cache")

    scores = _score_df.copy()
    scores["score"] = pd.to_numeric(scores["score"], errors="coerce")
    print(f"Score cache: {len(scores)} articles")
    scores.head(3)
    return (scores,)


@app.cell
def _(dataset, scores):
    eval_df = dataset.merge(
        scores[["score", "relevant", "justification"]].reset_index(),
        on="id",
        how="inner",
    ).dropna(subset=["score"])

    print(f"Evaluation set: {len(eval_df)} articles")
    print(eval_df.groupby("label")["score"].describe().round(3).to_string())
    eval_df[["title", "label", "score"]].head(5)
    return (eval_df,)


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
    return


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


@app.cell
def _(eval_df):
    fn_df = eval_df[(eval_df["label"] == 1) & (eval_df["score"] < 0.5)][
        ["title", "score", "justification"]
    ].sort_values("score")
    print(f"False negatives (threshold=0.5): {len(fn_df)}")
    fn_df
    return


@app.cell
def _(eval_df):
    fp_df = eval_df[(eval_df["label"] == 0) & (eval_df["score"] >= 0.5)][
        ["title", "score", "justification"]
    ].sort_values("score", ascending=False)
    print(f"False positives (threshold=0.5): {len(fp_df)}")
    fp_df
    return


@app.cell
def _():
    return


if __name__ == "__main__":
    app.run()
