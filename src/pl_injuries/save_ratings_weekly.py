# src/pl_injuries/save_ratings_weekly.py
# -------------------------------------------------------------
# Vad denna fil gör (förklaring för läraren):
# - Hämtar SENASTE veckan från player_stats_raw_weekly.
# - Räknar ut en slutlig "rating" (EN kolumn) per spelare.
#   * Baserad på: xG + 0.6*xAG (per 90), bonus för mål/assist (diminishing),
#     progression (PrgP + PrgC per 90), samt en liten minut-justering.
#   * Därefter vecko-skalas betygen så att:
#       - standard ≈ 6.0 (godkänd)
#       - min = 4.0
#       - > 8.5 är svårt (bara topp)
# - Sparar till player_ratings_weekly.rating (enda betygskolumnen).
# -------------------------------------------------------------

from __future__ import annotations

import argparse
import sqlite3
import numpy as np
import pandas as pd
from pl_injuries.paths import DB_PATH

DDL = """
CREATE TABLE IF NOT EXISTS player_ratings_weekly (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_year INTEGER NOT NULL,
  run_week INTEGER NOT NULL,
  player_name TEXT NOT NULL,
  squad TEXT NOT NULL,
  pos TEXT NOT NULL,
  minutes INTEGER NOT NULL,
  nineties REAL NOT NULL,
  xg REAL NOT NULL,
  xag REAL NOT NULL,
  gls INTEGER NOT NULL DEFAULT 0,
  ast INTEGER NOT NULL DEFAULT 0,
  rating REAL NOT NULL,
  UNIQUE (player_name, squad, run_year, run_week)
);
"""

def _latest_year_week(conn: sqlite3.Connection) -> tuple[int, int]:
    """Hämta senaste år/vecka från RAW-tabellen (så vi alltid räknar på senaste importen)."""
    row = conn.execute("""
        SELECT run_year, run_week, COUNT(*) AS n
        FROM player_stats_raw_weekly
        GROUP BY run_year, run_week
        ORDER BY run_year DESC, run_week DESC
        LIMIT 1
    """).fetchone()
    if not row:
        raise RuntimeError("Hittar ingen data i player_stats_raw_weekly.")
    return int(row[0]), int(row[1])

def _compute_weekly_rating(df: pd.DataFrame) -> pd.Series:
    """Se kommentarerna: detta är själva modellen + vecko-skalning."""
    df = df.copy()

    # Typsäkerhet
    for c in ["nineties", "xg", "xag", "prgp", "prgc"]:
        df[c] = pd.to_numeric(df.get(c, 0.0), errors="coerce").fillna(0.0)
    for c in ["gls", "ast", "minutes"]:
        df[c] = pd.to_numeric(df.get(c, 0), errors="coerce").fillna(0).astype(int)

    # Per 90 (undvik div/0)
    n90 = df["nineties"].replace(0, np.nan)

    # Baspoäng från chanser: (xG + 0.6*xAG) per 90, skala upp lite men cap:a
    per90_chance = ((df["xg"] + 0.6 * df["xag"]) / n90).fillna(0.0)
    base = (per90_chance * 7.0).clip(0.0, 7.0)

    # Bonus: mål/assist med avtagande marginalnytta (första bidrar mest)
    gls = df["gls"].astype(float)
    ast = df["ast"].astype(float)
    goal_pts   = 3.0 * (1 - (0.8 ** gls))
    assist_pts = 2.2 * (1 - (0.8 ** ast))

    # Progression: (PrgP + PrgC) per 90; cap:a vid ~12/90 → max ca +1.2p
    prog90 = ((df["prgp"] + df["prgc"]) / n90).fillna(0.0)
    prog_pts = np.clip(prog90 / 12.0, 0.0, 1.0) * 1.2

    # Minut-justering: liten malus <30min, liten bonus >300min (stabilitet)
    minutes = df["minutes"].astype(float)
    min_adj = np.where(minutes < 30, -0.5, 0.0) + np.where(minutes > 300, 0.3, 0.0)
    min_adj = pd.Series(min_adj, index=df.index)

    # Råpoäng innan skala (håll inom 0..10 för stabilitet)
    raw = (base + goal_pts + assist_pts + prog_pts + min_adj).clip(0.0, 10.0)

    # Vecko-skalning:
    # - Använd 5:e/95:e percentil som praktisk min/max för att ignorera outliers.
    # - Mappa till [4, 9] och forma med exponent 1.3 (svårare att nå övre delen).
    lo = float(np.nanquantile(raw, 0.05)) if len(raw) else 0.0
    hi = float(np.nanquantile(raw, 0.95)) if len(raw) else 1.0
    if hi <= lo:
        rating = pd.Series(6.0, index=raw.index)
    else:
        p = ((raw - lo) / (hi - lo)).clip(0.0, 1.0)
        p_shaped = p ** 1.3
        rating = 4.0 + 5.0 * p_shaped

    # Sista klipp: [4.0, 9.5] → >8.5 blir svårt och kräver top-of-week
    rating = rating.clip(4.0, 9.5)
    return rating

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true", help="Visa debug-info i konsolen")
    args = ap.parse_args()

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(DDL)

        y, w = _latest_year_week(conn)

        # Hämta underlag (inkl. progression) från RAW
        df = pd.read_sql_query(
            """
            SELECT run_year, run_week, player_name, squad, pos,
                   minutes, nineties, xg, xag, gls, ast,
                   COALESCE(prgp, 0.0) AS prgp,
                   COALESCE(prgc, 0.0) AS prgc
            FROM player_stats_raw_weekly
            WHERE run_year=? AND run_week=?
            """,
            conn, params=(y, w)
        )

        if df.empty:
            print(f"Ingen rådata för {y}-{w:02d}.")
            return 0

        # Räkna rating (EN kolumn)
        df["rating"] = _compute_weekly_rating(df)

        # Skriv idempotent: ta bort ev. gamla för veckan och skriv om
        conn.execute("DELETE FROM player_ratings_weekly WHERE run_year=? AND run_week=?", (y, w))

        recs = [
            (
                int(y), int(w),
                r.player_name, r.squad, r.pos,
                int(r.minutes), float(r.nineties), float(r.xg), float(r.xag),
                int(r.gls), int(r.ast),
                float(r.rating),
            )
            for r in df.itertuples(index=False)
        ]
        conn.executemany(
            """
            INSERT INTO player_ratings_weekly
                (run_year, run_week, player_name, squad, pos,
                 minutes, nineties, xg, xag, gls, ast, rating)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            recs
        )
        conn.commit()

        if args.debug:
            top = df.sort_values("rating", ascending=False).head(5)
            print(f"Sparade {len(df)} rader till player_ratings_weekly för vecka {y}-{w:02d}.")
            print("Topp 5 (rating, progression inkluderad):")
            print(top[["player_name","squad","rating","xg","xag","gls","ast","prgp","prgc","minutes"]].to_string(index=False))

        return len(df)

if __name__ == "__main__":
    raise SystemExit(main())
