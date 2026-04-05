"""Streamlit app for EBS-LLM — loaded by ``ebs-web`` via web.py."""

import pandas as pd
import plotly.express as px
import streamlit as st

from ebs_llm.db import get_connection, init_db


def _load_kb_map() -> pd.DataFrame:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT country_code, COUNT(*) AS event_count
               FROM events
               WHERE country_code IS NOT NULL
               GROUP BY country_code"""
        ).fetchall()
    return pd.DataFrame([dict(r) for r in rows], columns=["country_code", "event_count"])


def _load_articles(limit: int = 50) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT a.id, a.url, a.title, a.scraped_at,
                      a.score_interest, a.score_novelty, a.score_final
               FROM articles a
               WHERE a.score_final IS NOT NULL
               ORDER BY a.score_final DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        articles = [dict(r) for r in rows]
        for article in articles:
            events = conn.execute(
                "SELECT disease, location, date_start, population, epi_status"
                " FROM events WHERE article_id = ?",
                (article["id"],),
            ).fetchall()
            article["events"] = [dict(e) for e in events]
    return articles


st.set_page_config(page_title="EBS-LLM — Surveillance", layout="wide")
st.title("EBS-LLM — Epidemiological Event Surveillance")

try:
    init_db()
except Exception as exc:
    st.error(f"Database error: {exc}")
    st.stop()

# ── Choropleth map ─────────────────────────────────────────────────────────────
st.subheader("Active events by country (Knowledge Base)")
df_map = _load_kb_map()
if df_map.empty:
    st.info("No KB data yet — run `ebs-run` first.")
else:
    fig = px.choropleth(
        df_map,
        locations="country_code",
        color="event_count",
        color_continuous_scale="Reds",
        labels={"event_count": "Active events", "country_code": "Country"},
    )
    fig.update_layout(margin={"r": 0, "t": 0, "l": 0, "b": 0}, height=400)
    st.plotly_chart(fig, use_container_width=True)

st.divider()

# ── Articles table ─────────────────────────────────────────────────────────────
st.subheader("Recent articles ranked by final score")
articles = _load_articles()
if not articles:
    st.info("No processed articles yet — run `ebs-run` first.")
    st.stop()

for article in articles:
    score = article["score_final"]
    color = "🔴" if score >= 0.7 else "🟠" if score >= 0.4 else "🟡"
    with st.expander(f"{color} {article['title']} — score {score:.2f}"):
        col1, col2, col3 = st.columns(3)
        col1.metric("Interest", f"{article['score_interest']:.2f}")
        col2.metric("Novelty", f"{article['score_novelty']:.2f}")
        col3.metric("Final", f"{score:.2f}")
        st.markdown(f"[Source]({article['url']}) · {article['scraped_at'][:10]}")
        if article["events"]:
            st.markdown("**Extracted events**")
            st.dataframe(pd.DataFrame(article["events"]), hide_index=True, use_container_width=True)
        else:
            st.caption("No events extracted.")
