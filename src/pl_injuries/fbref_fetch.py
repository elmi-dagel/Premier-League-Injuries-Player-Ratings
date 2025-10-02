"""
fbref_fetch.py  — robust import av 'Players • Standard Stats' från sparad FBref-HTML
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from io import StringIO
from pathlib import Path
from typing import Optional, Tuple, List, Dict

import pandas as pd
from bs4 import BeautifulSoup, Comment

# -------------------- Paths / DB-schema --------------------

BASE_DIR = Path(__file__).resolve().parents[2]
HTML_PATH = BASE_DIR / "external" / "fbref" / "players_latest.html"
DB_PATH = BASE_DIR / "data" / "pl_injuries.sqlite"

DDL_CREATE = """
CREATE TABLE IF NOT EXISTS player_stats_raw_weekly (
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
  prgp REAL NOT NULL,
  prgc REAL NOT NULL,
  gls INTEGER NOT NULL DEFAULT 0,
  ast INTEGER NOT NULL DEFAULT 0,
  src_file TEXT NOT NULL,
  UNIQUE (player_name, squad, run_year, run_week)
);
"""

SQUAD_NORMALIZE = {
    "Manchester Utd": "Manchester United",
    "Newcastle Utd": "Newcastle United",
    "Tottenham": "Tottenham Hotspur",
    "Wolves": "Wolverhampton Wanderers",
    "Brighton": "Brighton and Hove Albion",
    "Nott'ham Forest": "Nottingham Forest",
    "West Ham": "West Ham United",
    "Sheffield Utd": "Sheffield United",
}

# -------------------- Hjälpare för html/kommentarer --------------------

def _strip_html_comments(s: str) -> str:
    """Tar bort <!-- ... --> (även över flera rader)."""
    return re.sub(r"<!--(.*?)-->", r"\1", s, flags=re.DOTALL)

def _find_table_in_dom_or_comments(full_html: str, debug: bool = False) -> Optional[str]:
    """Hitta table#stats_standard, även om den ligger i en HTML-kommentar."""
    soup = BeautifulSoup(full_html, "lxml")

    def dom_has_player_rows(tbl_tag) -> bool:
        if not tbl_tag:
            return False
        if tbl_tag.select("tr > th[data-stat='player']"):
            return True
        html = _strip_html_comments(str(tbl_tag))
        try:
            dfs = pd.read_html(StringIO(html), flavor="lxml")
            if dfs:
                df = max(dfs, key=lambda d: len(d))
                return len(df) > 1
        except Exception:
            pass
        return False

    dom_tbl = soup.find("table", id="stats_standard")
    if dom_tbl and dom_has_player_rows(dom_tbl):
        if debug: print("[DEBUG] Hittade table#stats_standard i DOM med spelarrader.")
        return _strip_html_comments(str(dom_tbl))

    comments = soup.find_all(string=lambda x: isinstance(x, Comment) and "table" in x)
    for c in comments:
        inner = BeautifulSoup(str(c), "lxml")
        tt = inner.find("table", id="stats_standard")
        if tt:
            if debug: print("[DEBUG] Hittade table#stats_standard i kommentar.")
            return _strip_html_comments(str(tt))

    return None

# -------------------- Läs tabell → DataFrame --------------------

def _manual_parse_rows(table_html: str, debug: bool = False) -> pd.DataFrame:
    """Manuell parser: plocka rader via data-stat-attribut."""
    soup = BeautifulSoup(table_html, "lxml")
    for c in soup.find_all(string=lambda t: isinstance(t, Comment)):
        c.replace_with(c.string)

    table = soup.find("table")
    if not table:
        return pd.DataFrame()

    rows: List[Dict[str, str]] = []
    for tr in table.find_all("tr"):
        td_player = tr.find("td", attrs={"data-stat": "player"})
        if td_player:
            player = td_player.get_text(strip=True)
        else:
            th = tr.find("th", attrs={"data-stat": "player"}) or tr.find("th", attrs={"scope": "row"})
            player = th.get_text(strip=True) if th else ""

        if not player or player.lower() == "player":
            continue

        def get_stat(key: str) -> str:
            td = tr.find("td", attrs={"data-stat": key})
            return td.get_text(strip=True) if td else ""

        row = {
            "Player": player,
            "Squad": get_stat("team") or get_stat("squad") or "",
            "Pos":   get_stat("position") or get_stat("pos") or "",
            "Min":   get_stat("minutes") or get_stat("min") or "",
            "90s":   get_stat("minutes_90s") or get_stat("90s") or "",
            "xG":    get_stat("xg") or "",
            "xAG":   get_stat("xg_assist") or get_stat("xag") or "",
            "PrgP":  get_stat("passes_prog") or get_stat("prgp") or "",
            "PrgC":  get_stat("carries_prog") or get_stat("prgc") or "",
            "Gls":   get_stat("goals") or get_stat("gls") or "",
            "Ast":   get_stat("assists") or get_stat("ast") or "",
        }
        rows.append(row)

    if debug: print(f"[DEBUG] Manuell parser: rader={len(rows)}")
    return pd.DataFrame(rows)

def _read_players_dataframe(table_html: str, debug: bool = False) -> pd.DataFrame:
    """Försök alltid manuell parser först, annars pandas.read_html."""
    manual = _manual_parse_rows(table_html, debug=debug)
    if not manual.empty:
        if debug: print("[DEBUG] Använder manuell parser (gav rader).")
        return manual

    if debug: print("[DEBUG] Manuell parser tom → pandas.read_html.")
    dfs = pd.read_html(StringIO(table_html), flavor="lxml")
    raw_df = max(dfs, key=lambda d: len(d)) if dfs else pd.DataFrame()
    return raw_df

# -------------------- Städning → vårt schema --------------------

def _to_int(x) -> int:
    try: return int(float(str(x).replace(",", "").strip()))
    except Exception: return 0

def _to_float(x) -> float:
    try: return float(str(x).replace(",", "").strip())
    except Exception: return 0.0

def _tidy_player_df(df: pd.DataFrame, debug: bool = False) -> pd.DataFrame:
    """Normalisera kolumner till vårt DB-schema."""
    df = df.copy()
    if df.empty: return df

    if "Player" in df.columns:
        df = df[df["Player"].astype(str).str.lower() != "player"]

    needed = ["Player", "Squad", "Pos", "Min", "90s", "xG", "xAG", "PrgP", "PrgC", "Gls", "Ast"]
    for c in needed:
        if c not in df.columns:
            df[c] = ""

    df["Player"] = df["Player"].astype(str).str.strip()
    df["Squad"]  = df["Squad"].astype(str).str.strip()
    df["Pos"]    = df["Pos"].astype(str).str.strip()
    df = df[(df["Player"] != "") & (df["Squad"] != "")]

    df["Min"]  = df["Min"].map(_to_int)
    df["90s"]  = df["90s"].map(_to_float)
    df["xG"]   = df["xG"].map(_to_float)
    df["xAG"]  = df["xAG"].map(_to_float)
    df["PrgP"] = df["PrgP"].map(_to_float)
    df["PrgC"] = df["PrgC"].map(_to_float)
    df["Gls"]  = df["Gls"].map(_to_int)
    df["Ast"]  = df["Ast"].map(_to_int)

    df["Squad"] = df["Squad"].map(lambda s: SQUAD_NORMALIZE.get(str(s), str(s)))

    tidy = df[needed].reset_index(drop=True)
    if debug: print(f"[DEBUG] Efter städning: rader={len(tidy)}")
    return tidy

# -------------------- DB --------------------

def _latest_year_week() -> Tuple[int, int]:
    from datetime import datetime
    y, w, _ = datetime.utcnow().isocalendar()
    return int(y), int(w)

def _write_to_db(tidy: pd.DataFrame, year: int, week: int, force: bool = False) -> None:
    out = pd.DataFrame({
        "run_year": year,
        "run_week": week,
        "player_name": tidy["Player"],
        "squad": tidy["Squad"],
        "pos": tidy["Pos"],
        "minutes": tidy["Min"].astype(int),
        "nineties": tidy["90s"].astype(float),
        "xg": tidy["xG"].astype(float),
        "xag": tidy["xAG"].astype(float),
        "prgp": tidy["PrgP"].astype(float),
        "prgc": tidy["PrgC"].astype(float),
        "gls": tidy["Gls"].astype(int),
        "ast": tidy["Ast"].astype(int),
        "src_file": HTML_PATH.name,
    })

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(DDL_CREATE)
        if force:
            conn.execute("DELETE FROM player_stats_raw_weekly WHERE run_year=? AND run_week=?", (year, week))
        out.to_sql("player_stats_raw_weekly", conn, if_exists="append", index=False)

    print(f"Importerade {len(out)} spelare till player_stats_raw_weekly (vecka {year}-{week:02d}).")

# -------------------- main --------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args(argv)

    if args.debug: print(f"[DEBUG] Läser HTML från: {HTML_PATH}")
    if not HTML_PATH.exists():
        raise FileNotFoundError(f"Hittar inte filen: {HTML_PATH}")

    full_html = HTML_PATH.read_text(encoding="utf-8", errors="ignore")
    table_html = _find_table_in_dom_or_comments(full_html, debug=args.debug)
    if not table_html:
        raise RuntimeError("Kunde inte hitta Players-tabellen i HTML.")

    raw_df = _read_players_dataframe(table_html, debug=args.debug)
    tidy = _tidy_player_df(raw_df, debug=args.debug)

    year, week = _latest_year_week()
    _write_to_db(tidy, year, week, force=args.force)
    return len(tidy)

if __name__ == "__main__":
    raise SystemExit(main())
