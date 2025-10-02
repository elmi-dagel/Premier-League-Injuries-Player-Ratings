# app.py
# --------------------------------------------
# Streamlit-dashboard för PL-skador + Rating
# Vad sidan gör (förklarat kort):
# 1) Läser spelardata (rating m.m.) från SQLite: data/pl_injuries.sqlite
# 2) Visar toppspelare, skadeläge per lag, trend över veckor, samt full tabell
# 3) Filtrerar på vald vecka och minimiantal minuter
# 4) Viktigt: Appen använder ENDA betygskolumnen "rating" (inte "player_rating")
# 5) Progressiva passningar (PrgP, PrgC) visas öppet (vi gömmer dem inte)
# --------------------------------------------

from __future__ import annotations
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
import altair as alt

# ---- Var databasen ligger (enligt din projektstruktur) ----
DB_PATH = Path("data/pl_injuries.sqlite")

# ---- Grundinställningar för Streamlit (titel, layout, tema-känsla) ----
st.set_page_config(
    page_title="PL: Skador & Rating",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---- Liten CSS för "card"-känsla och renare tabeller ----
st.markdown(
    """
    <style>
      .block-container {padding-top: 1.2rem; padding-bottom: 2rem;}
      .stDataFrame {border: 0 !important;}
      .metric-card {background: #11161d; padding: 14px 16px; border-radius: 12px; border: 1px solid #273142;}
      .metric-title {font-size: 0.86rem; color: #9fb3c8; margin-bottom: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
      .metric-value {font-size: 1.4rem; font-weight: 700; color: #e6edf3;}
      .metric-sub {font-size: 0.9rem; color: #b5c7d8;}
      .section-divider {height: 1px; background: #273142; margin: 18px 0;}
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Databas-hjälpare
# -----------------------------------------------------------------------------

def _connect() -> sqlite3.Connection:
    """
    Öppna databasen i read-only-läge.
    Motivering: pipelinen kan skriva samtidigt; read-only minskar låsproblem.
    """
    if not DB_PATH.exists():
        st.error(f"Databas saknas: {DB_PATH}")
        st.stop()
    uri = f"file:{DB_PATH.as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True, check_same_thread=False)

@st.cache_data(ttl=60)
def list_available_weeks() -> pd.DataFrame:
    """
    Hämta alla (år, vecka) där det finns rating-rader (dvs. veckor som går att välja).
    Vi sorterar nyast först; det gör selectbox enklare.
    """
    with _connect() as conn:
        df = pd.read_sql_query(
            """
            SELECT run_year, run_week, COUNT(*) AS n
            FROM player_ratings_weekly
            GROUP BY run_year, run_week
            ORDER BY run_year DESC, run_week DESC
            """,
            conn,
        )
    return df

@st.cache_data(ttl=60)
def load_week_data(year: int, week: int):
    """
    Läs veckans rating-rader och snabbt merge:a in progression från RAW.
    - rating hämtas från player_ratings_weekly (enda betygskolumnen).
    - prgp/prgc hämtas via LEFT JOIN från player_stats_raw_weekly (samma vecka).
    """
    with _connect() as conn:
        ratings = pd.read_sql_query(
            """
            SELECT
                r.player_name, r.squad, r.pos, r.minutes, r.nineties,
                r.xg, r.xag, r.gls, r.ast,
                COALESCE(s.prgp, 0.0) AS prgp,
                COALESCE(s.prgc, 0.0) AS prgc,
                r.rating,              -- ENDA betygskolumnen (viktig för tydlighet)
                r.run_year, r.run_week
            FROM player_ratings_weekly r
            LEFT JOIN player_stats_raw_weekly s
              ON s.player_name = r.player_name
             AND s.squad       = r.squad
             AND s.run_year    = r.run_year
             AND s.run_week    = r.run_week
            WHERE r.run_year=? AND r.run_week=?
            """,
            conn,
            params=(year, week),
        )
        injuries = pd.read_sql_query(
            """
            SELECT team_name, COUNT(*) AS injured
            FROM pl_injuries_weekly
            WHERE run_year=? AND run_week=? AND status != 'a'
            GROUP BY team_name
            """,
            conn,
            params=(year, week),
        )
    # Typstäd: se till att numeriska kolumner är numeriska (ger stabila grafer/tabeller)
    for col in ["minutes", "gls", "ast"]:
        if col in ratings.columns:
            ratings[col] = pd.to_numeric(ratings[col], errors="coerce").fillna(0).astype(int)
    for col in ["xg", "xag", "prgp", "prgc", "rating", "nineties"]:
        if col in ratings.columns:
            ratings[col] = pd.to_numeric(ratings[col], errors="coerce").fillna(0.0)
    return ratings, injuries

@st.cache_data(ttl=60)
def load_trend_for_year(year: int):
    """
    Hämta veckotrend för valt år (genomsnittlig rating per vecka).
    Vi använder rating direkt (ingen alternativ kolumn).
    """
    with _connect() as conn:
        trend = pd.read_sql_query(
            """
            SELECT run_year, run_week, AVG(rating) AS avg_rating
            FROM player_ratings_weekly
            WHERE run_year=?
            GROUP BY run_year, run_week
            ORDER BY run_year, run_week
            """,
            conn,
            params=(year,),
        )
    return trend

@st.cache_data(ttl=60)
def load_prev_week(year: int, week: int):
    """
    Hämta "närmast föregående" vecka som finns i DB.
    Varför inte bara week-1? För att dataset kan sakna en vecka
    eller vara i årsskifte. Denna metod gör sektionen stabil.
    """
    weeks = list_available_weeks()
    if weeks.empty:
        return pd.DataFrame()
    prev_rows = weeks[
        (weeks["run_year"] < year) |
        ((weeks["run_year"] == year) & (weeks["run_week"] < week))
    ]
    if prev_rows.empty:
        return pd.DataFrame()
    prev_y = int(prev_rows.iloc[0]["run_year"])
    prev_w = int(prev_rows.iloc[0]["run_week"])
    with _connect() as conn:
        prev = pd.read_sql_query(
            """
            SELECT player_name, squad, rating
            FROM player_ratings_weekly
            WHERE run_year=? AND run_week=?
            """,
            conn,
            params=(prev_y, prev_w),
        )
    return prev

# -----------------------------------------------------------------------------
# Sidebar: val av vecka + filter
# -----------------------------------------------------------------------------

st.sidebar.title("⚽ PL-dashboard")

weeks_df = list_available_weeks()
if weeks_df.empty:
    st.error("Hittar inga rating-rader ännu. Kör pipelinen först.")
    st.stop()

# Endast giltiga veckor – välj via selectbox (nyast förifylld)
weeks_df = weeks_df.copy()
weeks_df["label"] = weeks_df.apply(lambda r: f"v{int(r.run_week):02d} · {int(r.run_year)}", axis=1)
choice = st.sidebar.selectbox("Vecka", weeks_df["label"].tolist(), index=0)
sel = weeks_df.iloc[weeks_df["label"].tolist().index(choice)]
year, week = int(sel.run_year), int(sel.run_week)

# En enkel slider för minutgräns (hjälper oss visa "stabila" prestationer)
min_minutes = st.sidebar.slider("Min minuter", 0, 540, 200, 10)

# -----------------------------------------------------------------------------
# Hämta data utifrån valda filter
# -----------------------------------------------------------------------------

ratings_raw, injuries = load_week_data(year, week)
ratings = ratings_raw.copy()
if "minutes" in ratings.columns:
    ratings = ratings[ratings["minutes"] >= min_minutes]

# -----------------------------------------------------------------------------
# Sidhuvud och snabba totalsiffror
# -----------------------------------------------------------------------------

st.title("📊 Premier League — Skador & Rating")
st.caption(f"Vecka **{week}**, {year} · Minutgräns: **{min_minutes}**")

total_players = len(ratings_raw)          # hur många rader som finns denna vecka (innan minutfilter)
filtered_players = len(ratings)           # hur många som visas efter minutfiltret
inj_teams = int(injuries["injured"].gt(0).sum()) if not injuries.empty else 0  # antal lag med minst 1 problemspelare

c1, c2, c3 = st.columns(3)
with c1:
    st.markdown('<div class="metric-card"><div class="metric-title">Antal spelare (totalt denna vecka)</div>'
                f'<div class="metric-value">{total_players}</div></div>', unsafe_allow_html=True)
with c2:
    st.markdown('<div class="metric-card"><div class="metric-title">Antal spelare (efter minut-filter)</div>'
                f'<div class="metric-value">{filtered_players}</div></div>', unsafe_allow_html=True)
with c3:
    st.markdown('<div class="metric-card"><div class="metric-title">Lag med skador (≥1 spelare)</div>'
                f'<div class="metric-value">{inj_teams}</div></div>', unsafe_allow_html=True)

st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

# -----------------------------------------------------------------------------
# Sektion: Topp 10-spelare (rating)
# -----------------------------------------------------------------------------

st.subheader("🔥 Topp 10 spelare (Rating)")
if ratings.empty:
    st.info("Inga spelare matchar just nu ditt filter. Prova sänk minutgränsen eller välj en annan vecka.")
else:
    top10 = ratings.sort_values("rating", ascending=False).head(10)

    # Visa 10 "kort" (5 per rad) med rating + snabba G/A och minuter
    cols = st.columns(5)
    for i, row in enumerate(top10.itertuples(index=False)):
        gls = int(getattr(row, "gls", 0))
        ast = int(getattr(row, "ast", 0))
        with cols[i % 5]:
            st.markdown(
                f"""
                <div class="metric-card">
                  <div class="metric-title">{row.player_name} <span style="opacity:0.7">({row.squad})</span></div>
                  <div class="metric-value">{row.rating:.2f}</div>
                  <div class="metric-sub">G {gls} · A {ast} · {int(row.minutes)} min</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

# -----------------------------------------------------------------------------
# Sektion: Skadeläge per lag (antal problemspelare)
# -----------------------------------------------------------------------------

st.subheader("🩼 Skadeläge per lag (antal problemspelare)")
if injuries.empty:
    st.info("Ingen injury-data tillgänglig för denna vecka.")
else:
    inj_chart = (
        alt.Chart(injuries)
        .mark_bar()
        .encode(
            x=alt.X("team_name:N",
                    sort=alt.SortField(field="injured", order="descending"),
                    title="Lag"),
            y=alt.Y("injured:Q", title="Antal skadade"),
            tooltip=["team_name", "injured"],
        )
        .properties(height=300)
        .configure_view(stroke=None)
        .configure_axis(grid=False)
    )
    st.altair_chart(inj_chart, use_container_width=True)

# -----------------------------------------------------------------------------
# Sektion: Trend över veckor (genomsnittlig rating)
# -----------------------------------------------------------------------------

st.subheader("📈 Vecko-trend (genomsnittlig Rating)")
trend = load_trend_for_year(year)
if trend.empty:
    st.info("Ingen trenddata att visa för valt år.")
else:
    trend_chart = (
        alt.Chart(trend)
        .mark_line(point=True)
        .encode(
            x=alt.X("run_week:O", title="Vecka"),
            y=alt.Y("avg_rating:Q", title="Genomsnittlig rating"),
            tooltip=["run_week", alt.Tooltip("avg_rating:Q", format=".2f")],
        )
        .properties(height=280)
        .configure_view(stroke=None)
        .configure_axis(grid=False)
    )
    st.altair_chart(trend_chart, use_container_width=True)

# -----------------------------------------------------------------------------
# Sektion: Störst klättring vs föregående vecka
# -----------------------------------------------------------------------------

st.subheader("📊 Störst klättring vs föregående vecka")
prev = load_prev_week(year, week)
if prev.empty or ratings_raw.empty:
    st.info("Ingen föregående vecka hittades eller saknas data.")
else:
    # Join på (player_name, squad) och räkna delta i rating
    curr = ratings_raw[["player_name", "squad", "rating"]].copy()
    merged = (
        curr.merge(prev, on=["player_name", "squad"], how="left", suffixes=("", "_prev"))
            .fillna({"rating_prev": 0.0})
    )
    merged["delta"] = merged["rating"] - merged["rating_prev"]
    climbers = merged.sort_values("delta", ascending=False).head(10)
    if not climbers.empty:
        st.dataframe(
            climbers[["player_name", "squad", "rating_prev", "rating", "delta"]]
            .rename(columns={
                "rating_prev": "rating_förra",
                "rating": "rating_nu",
                "delta": "förändring"
            }),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Ingen meningsfull förändring att visa.")

# -----------------------------------------------------------------------------
# Sektion: Full lista + Export
# -----------------------------------------------------------------------------

st.subheader("📋 Full lista (filtrerat på minuter)")
display_cols = [
    "player_name", "squad", "pos", "minutes",
    "gls", "ast", "xg", "xag",
    "prgp", "prgc",    # progression visas öppet
    "rating"          # ENDA betygskolumnen
]
display_cols = [c for c in display_cols if c in ratings.columns]

st.dataframe(
    ratings[display_cols].sort_values("rating", ascending=False),
    use_container_width=True,
    hide_index=True,
)

# Exportera exakt det användaren ser i tabellen ovan (CSV)
if not ratings.empty:
    csv_bytes = ratings[display_cols].to_csv(index=False).encode("utf-8")
    st.download_button(
        "Ladda ner filtrerad CSV",
        data=csv_bytes,
        file_name=f"ratings_{year}-{week:02d}_min{min_minutes}.csv",
        mime="text/csv",
    )
