# injuries_etl.py
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from .read import fetch_players_and_teams
from .process import transform
from .save import get_conn, init_db, upsert_rows
from .summary import refresh_latest_summary
from .metrics import (
    refresh_position_risk_latest,
    refresh_problem_delta_latest,
)


BASE_DIR = Path(__file__).parent.resolve()
LOG_FILE = BASE_DIR / "logs" / "app.log"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()]
)
logger = logging.getLogger("pl_injuries")

def main() -> int:
    try:
        logger.info("Injury pipeline started.")
        players, teams = fetch_players_and_teams()
        rows = transform(players, teams)

        conn = get_conn()
        init_db(conn)
        n = upsert_rows(conn, rows)

        # Summering + metrics för senaste veckan
        refresh_latest_summary()
        refresh_position_risk_latest()
        refresh_problem_delta_latest()

        logger.info("Injury pipeline finished. Upserted %d rows.", n)
        return 0
    except Exception as e:
        logger.exception("Pipeline failed: %s", e)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
