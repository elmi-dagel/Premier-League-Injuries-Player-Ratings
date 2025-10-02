import sqlite3
import unittest

# ✅ Nya imports via paketet
from pl_injuries.process import transform
from pl_injuries.save import init_db, upsert_rows


class TestTransform(unittest.TestCase):
    def test_transform_returns_problem_players_with_week(self):
        # 1 frisk, 1 problem → vi förväntar oss 1 rad ut
        players = [
            {"id": 1, "first_name": "A", "second_name": "Ok", "team": 1, "status": "a", "news": ""},
            {"id": 2, "first_name": "B", "second_name": "Skadad", "team": 1, "status": "i", "news": "Hamstring"},
        ]
        teams = [{"id": 1, "name": "Arsenal"}]

        rows = transform(players, teams)
        self.assertEqual(len(rows), 1)                 # bara en problemspelare
        r = rows[0]
        # nyckelfält finns och är rimliga
        self.assertEqual(r["player_id"], 2)
        self.assertEqual(r["team_name"], "Arsenal")
        self.assertTrue(r["run_year"] > 2000)
        self.assertTrue(1 <= r["run_week"] <= 53)


class TestUpsert(unittest.TestCase):
    def test_upsert_idempotent(self):
        # In-memory DB för enkelhet (inga fil-lås)
        with sqlite3.connect(":memory:") as conn:
            init_db(conn)
            row = {
                "player_id": 9, "player_name": "H Kane", "team_name": "Spurs",
                "status": "i", "news": "Knock", "run_ts":"2025-08-30T08:00:00Z",
                "run_year": 2025, "run_week": 35
            }
            # första gången: INSERT
            self.assertEqual(upsert_rows(conn, [row]), 1)
            # samma spelare samma vecka (ny status): UPDATE, ej ny rad
            row["status"] = "d"
            self.assertEqual(upsert_rows(conn, [row]), 1)

            count, status = conn.execute("""
                SELECT COUNT(*), MAX(status)
                FROM pl_injuries_weekly
                WHERE player_id=9 AND run_year=2025 AND run_week=35
            """).fetchone()
            self.assertEqual(count, 1)     # bara en rad kvar
            self.assertEqual(status, "d")  # uppdaterad status


if __name__ == "__main__":
    unittest.main()
