
from __future__ import annotations
import sqlite3
from dataclasses import dataclass
from typing import Tuple, Optional

DB_PATH = "data/pl_injuries.sqlite"

@dataclass
class YearWeek:
    year: int
    week: int

def _get_conn(conn: Optional[sqlite3.Connection] = None) -> sqlite3.Connection:
    return conn if conn is not None else sqlite3.connect(DB_PATH)

def _latest_year_week(conn: sqlite3.Connection) -> YearWeek:
    row = conn.execute("""
        SELECT run_year, run_week
        FROM pl_injuries_weekly
        ORDER BY run_year DESC, run_week DESC
        LIMIT 1
    """).fetchone()
    if not row:
        raise RuntimeError("Hittar ingen data i pl_injuries_weekly.")
    return YearWeek(int(row[0]), int(row[1]))

def _weeks_ago(conn: sqlite3.Connection, base: YearWeek, weeks_back: int) -> Optional[YearWeek]:
    # Enkel variant: anta samma år och subtrahera veckor; om det inte finns i DB, returnera None
    target_week = base.week - weeks_back
    target_year = base.year
    if target_week <= 0:
        # mycket enkel wrap (räkna bakåt ett år). Om saknas i DB, faller vi tillbaka till None.
        target_year = base.year - 1
        # hämta max vecka föregående år
        row = conn.execute("""
            SELECT MAX(run_week) FROM pl_injuries_weekly WHERE run_year=?
        """, (target_year,)).fetchone()
        if row and row[0]:
            target_week = int(row[0]) + target_week  # target_week är negativt eller 0
    # Verifiera att veckan finns
    chk = conn.execute("""
        SELECT 1 FROM pl_injuries_weekly WHERE run_year=? AND run_week=? LIMIT 1
    """, (target_year, target_week)).fetchone()
    if not chk:
        return None
    return YearWeek(target_year, target_week)

def ensure_schema(conn: sqlite3.Connection) -> None:
    # Summering per lag (nu: total antal problemspelare per lag)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS position_risk_weekly (
            run_year INTEGER NOT NULL,
            run_week INTEGER NOT NULL,
            team_name TEXT NOT NULL,
            injured_count INTEGER NOT NULL,
            PRIMARY KEY (run_year, run_week, team_name)
        )
    """)
    # Delta mot tidigare vecka (default: 3 veckor bakåt)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS problem_delta_weekly (
            run_year INTEGER NOT NULL,
            run_week INTEGER NOT NULL,
            compare_year INTEGER,
            compare_week INTEGER,
            team_name TEXT NOT NULL,
            injured_now INTEGER NOT NULL,
            injured_then INTEGER NOT NULL,
            delta INTEGER NOT NULL,
            PRIMARY KEY (run_year, run_week, team_name)
        )
    """)
    conn.commit()

def refresh_position_risk_latest(conn: Optional[sqlite3.Connection] = None) -> Tuple[int, YearWeek]:
    """
    Räknar antalet skadade/problemspelare per lag för senaste vecka i pl_injuries_weekly
    och skriver till position_risk_weekly (en rad per lag).
    """
    c = _get_conn(conn)
    ensure_schema(c)
    yw = _latest_year_week(c)

    # Hämta counts per lag
    # Antagande: varje rad i pl_injuries_weekly representerar en "problem"-spelare (status != 'a')
    rows = c.execute("""
        SELECT team_name, COUNT(*) AS n
        FROM pl_injuries_weekly
        WHERE run_year=? AND run_week=?
        GROUP BY team_name
    """, (yw.year, yw.week)).fetchall()

    # Skriv idempotent
    c.execute("DELETE FROM position_risk_weekly WHERE run_year=? AND run_week=?", (yw.year, yw.week))
    c.executemany("""
        INSERT INTO position_risk_weekly (run_year, run_week, team_name, injured_count)
        VALUES (?, ?, ?, ?)
    """, [(yw.year, yw.week, team, int(n)) for (team, n) in rows])
    c.commit()
    return len(rows), yw

def refresh_problem_delta_latest(conn: Optional[sqlite3.Connection] = None, weeks_back: int = 3) -> Tuple[int, YearWeek, Optional[YearWeek]]:
    """
    Beräknar delta mot en tidigare vecka (default 3 veckor bakåt) och skriver till problem_delta_weekly.
    Om jämförelsevecka saknas i DB lägger vi injured_then=0.
    """
    c = _get_conn(conn)
    ensure_schema(c)
    cur = _latest_year_week(c)
    prev = _weeks_ago(c, cur, weeks_back)

    # Counts nu
    now_rows = c.execute("""
        SELECT team_name, COUNT(*) AS n
        FROM pl_injuries_weekly
        WHERE run_year=? AND run_week=?
        GROUP BY team_name
    """, (cur.year, cur.week)).fetchall()
    now_map = {team: int(n) for (team, n) in now_rows}

    # Counts då
    if prev:
        then_rows = c.execute("""
            SELECT team_name, COUNT(*) AS n
            FROM pl_injuries_weekly
            WHERE run_year=? AND run_week=?
            GROUP BY team_name
        """, (prev.year, prev.week)).fetchall()
        then_map = {team: int(n) for (team, n) in then_rows}
    else:
        then_map = {}

    # Alla lag vi känner till
    teams = sorted(set(now_map.keys()) | set(then_map.keys()))

    # Idempotent skrivning
    c.execute("DELETE FROM problem_delta_weekly WHERE run_year=? AND run_week=?", (cur.year, cur.week))
    recs = []
    for t in teams:
        n_now = now_map.get(t, 0)
        n_then = then_map.get(t, 0)
        recs.append((cur.year, cur.week, prev.year if prev else None, prev.week if prev else None, t, n_now, n_then, n_now - n_then))

    c.executemany("""
        INSERT INTO problem_delta_weekly
            (run_year, run_week, compare_year, compare_week, team_name, injured_now, injured_then, delta)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, recs)
    c.commit()
    return len(recs), cur, prev
