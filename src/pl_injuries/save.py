import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()             
DB_PATH = BASE_DIR / "data" / "pl_injuries.sqlite"     


DDL = """
CREATE TABLE IF NOT EXISTS pl_injuries_weekly (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  player_id INTEGER NOT NULL,
  player_name TEXT NOT NULL,
  team_name TEXT NOT NULL,
  status TEXT NOT NULL,
  news TEXT,
  run_ts TEXT NOT NULL,
  run_year INTEGER NOT NULL,
  run_week INTEGER NOT NULL,
  UNIQUE (player_id, run_year, run_week)
);
"""

UPSERT = """
INSERT INTO pl_injuries_weekly
(player_id, player_name, team_name, status, news, run_ts, run_year, run_week)
VALUES (:player_id, :player_name, :team_name, :status, :news, :run_ts, :run_year, :run_week)
ON CONFLICT(player_id, run_year, run_week) DO UPDATE SET
  player_name=excluded.player_name,
  team_name=excluded.team_name,
  status=excluded.status,
  news=excluded.news,
  run_ts=excluded.run_ts;
"""

def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db(conn):
    conn.execute(DDL)
    conn.commit()

def upsert_rows(conn, rows):
    if not rows:
        return 0
    with conn:
        conn.executemany(UPSERT, rows)
    return len(rows)
