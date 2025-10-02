# src/pl_injuries/ratings.py
"""
Central rating-logik.
- Tar in en DataFrame (från player_stats_raw_weekly eller motsv.) med kolumner:
  ['player_name','squad','pos','minutes','nineties','xg','xag','gls','ast','prgp','prgc', ...]
- Returnerar en DataFrame med samma kolumner + 'player_rating' (1–10 skala).

Designmål:
- 10 ≈ "perfekt" anfallsmatch (t.ex. hattrick ≈ 3.0 mål/90).
- Mål prioriteras högst, sedan assist, därefter xG/xAG, sist progression.
- Robust mot saknade kolumner och noll minuter.
"""

from __future__ import annotations
import pandas as pd
import numpy as np

__all__ = ["rate_players", "rate_players_0to10"]  # exportera båda namnen


def _ensure_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # Standardisera kolumnnamn
    df.columns = [str(c).strip() for c in df.columns]

    # Tvinga minst följande kolumner att finnas
    defaults = {
        "player_name": "",
        "squad": "",
        "pos": "",
        "minutes": 0,
        "nineties": np.nan,
        "xg": 0.0,
        "xag": 0.0,
        "gls": 0,
        "ast": 0,
        "prgp": 0.0,
        "prgc": 0.0,
    }
    for k, v in defaults.items():
        if k not in df.columns:
            df[k] = v

    # Fyll/derivera nineties
    if df["nineties"].isna().any():
        df["nineties"] = df["nineties"].fillna(0.0)
    # Om nineties saknas eller är 0 men minutes finns -> räkna upp
    mask_zero_n90 = (df["nineties"] <= 0) & (df["minutes"].fillna(0) > 0)
    df.loc[mask_zero_n90, "nineties"] = df.loc[mask_zero_n90, "minutes"].astype(float) / 90.0

    # Typkonverteringar & NaN-hantering
    num_cols_float = ["xg", "xag", "prgp", "prgc"]
    num_cols_int = ["gls", "ast", "minutes"]
    for c in num_cols_float:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    for c in num_cols_int:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)

    # Rimliga strängar
    for c in ["player_name", "squad", "pos"]:
        df[c] = df[c].fillna("").astype(str).str.strip()

    return df


def _component_scores(df: pd.DataFrame) -> pd.DataFrame:
    """Beräkna komponentpoäng (0–1) per 90 med caps."""
    n90 = df["nineties"].replace(0, np.nan)  # undvik div/0; blir NaN -> fillna(0) nedan

    g90  = (df["gls"] / n90).fillna(0.0)
    a90  = (df["ast"] / n90).fillna(0.0)
    xa90 = ((df["xg"] + df["xag"]) / n90).fillna(0.0)
    prog90 = ((df["prgp"] + df["prgc"]) / n90).fillna(0.0)

    # Caps för "full pott" (≈ topp-prestation)
    # - 3 mål/90 => maximal mål-komponent
    # - 2 assist/90 => maximal assist-komponent
    # - 1.2 xG+xAG/90 => maximal expected-komponent
    # - 15 progression/90 => maximal progression-komponent
    score_g = np.clip(g90 / 3.0, 0.0, 1.0)
    score_a = np.clip(a90 / 2.0, 0.0, 1.0)
    score_x = np.clip(xa90 / 1.2, 0.0, 1.0)
    score_p = np.clip(prog90 / 15.0, 0.0, 1.0)

    out = pd.DataFrame({
        "score_g": score_g,
        "score_a": score_a,
        "score_x": score_x,
        "score_p": score_p,
    }, index=df.index)

    return out


def _combine_scores(scores: pd.DataFrame) -> pd.Series:
    """
    Kombinera komponenter till [0,1] med vikter.
    Högst vikt på mål, därefter assist, xG/xAG, sedan progression.
    """
    w_g, w_a, w_x, w_p = 0.55, 0.25, 0.15, 0.05
    raw01 = (
        w_g * scores["score_g"] +
        w_a * scores["score_a"] +
        w_x * scores["score_x"] +
        w_p * scores["score_p"]
    )
    # Säkerställ [0,1]
    raw01 = np.clip(raw01, 0.0, 1.0)
    return raw01


def _to_scale_1_10(raw01: pd.Series) -> pd.Series:
    """Skala [0,1] -> [1,10]."""
    return 1.0 + 9.0 * raw01


def rate_players(df_in: pd.DataFrame) -> pd.DataFrame:
    """
    Publik funktion som används av andra moduler (save_ratings_weekly.py, export, app, etc).
    Returnerar en DF med 'player_rating' (1–10) och originalkolumnerna bevarade.
    """
    df = _ensure_cols(df_in)

    scores = _component_scores(df)
    raw01 = _combine_scores(scores)
    rating = _to_scale_1_10(raw01)

    out = df.copy()
    out["player_rating"] = rating.astype(float)
    return out


# --- Alias för tester/annan kod som förväntar sig detta namn ---
def rate_players_0to10(df_in: pd.DataFrame) -> pd.DataFrame:
    """
    Alias till rate_players (samma 1–10-skala).
    Lämnar kolumnerna intakta och lägger till 'player_rating'.
    """
    return rate_players(df_in)

