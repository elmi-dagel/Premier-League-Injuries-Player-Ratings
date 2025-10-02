# summary.py
import logging
import sqlite3
from pathlib import Path

DB_PATH = Path("data/pl_injuries.sqlite")

DDL = """
CREATE TABLE IF NOT EXISTS injuries_summary_weekly (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  team_name TEXT NOT NULL,
  run_year INTEGER NOT NULL,
  run_week INTEGER NOT NULL,
  injured_cnt INTEGER NOT NULL,
  doubtful_cnt INTEGER NOT NULL,
  suspended_cnt INTEGER NOT NULL,
  unavailable_cnt INTEGER NOT NULL,
  total_problem_cnt INTEGER NOT NULL,
  UNIQUE (team_name, run_year, run_week)
);
"""

UPSERT = """
INSERT INTO injuries_summary_weekly (
  team_name, run_year, run_week,
  injured_cnt, doubtful_cnt, suspended_cnt, unavailable_cnt, total_problem_cnt
)
SELECT
  team_name,
  run_year,
  run_week,
  SUM(CASE WHEN status='i' THEN 1 ELSE 0 END),
  SUM(CASE WHEN status='d' THEN 1 ELSE 0 END),
  SUM(CASE WHEN status='s' THEN 1 ELSE 0 END),
  SUM(CASE WHEN status IN ('u','n') THEN 1 ELSE 0 END),
  COUNT(*)
FROM pl_injuries_weekly
WHERE run_year=? AND run_week=?
GROUP BY team_name, run_year, run_week
ON CONFLICT(team_name, run_year, run_week) DO UPDATE SET
  injured_cnt=excluded.injured_cnt,
  doubtful_cnt=excluded.doubtful_cnt,
  suspended_cnt=excluded.suspended_cnt,
  unavailable_cnt=excluded.unavailable_cnt,
  total_problem_cnt=excluded.total_problem_cnt;
"""

def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH)

def latest_year_week(conn: sqlite3.Connection) -> tuple[int, int]:
    row = conn.execute(
        "SELECT run_year, run_week FROM pl_injuries_weekly "
        "ORDER BY run_year DESC, run_week DESC LIMIT 1"
    ).fetchone()
    if not row:
        raise RuntimeError("No data in pl_injuries_weekly yet.")
    return int(row[0]), int(row[1])

def refresh_latest_summary() -> int:
    logging.getLogger("pl_injuries").info("Refreshing weekly summary…")
    with get_conn() as conn:
        conn.execute(DDL)
        y, w = latest_year_week(conn)
        cur = conn.execute(UPSERT, (y, w))
        conn.commit()
        return cur.rowcount

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    n = refresh_latest_summary()
    print(f"Summary refreshed, rows upserted: {n}")
