import unittest
import pandas as pd

from pl_injuries.ratings import rate_players_0to10


class TestRatings(unittest.TestCase):
    def test_rate_players_basic(self):
        # Minimal DF med det vi behöver
        df = pd.DataFrame([
            {"Player": "A", "Squad": "X", "Pos": "FW", "Min": 90, "90s": 1.0, "xG": 0.5, "xAG": 0.2, "PrgP": 3, "PrgC": 2, "Gls": 1, "Ast": 0},
            {"Player": "B", "Squad": "Y", "Pos": "MF", "Min": 90, "90s": 1.0, "xG": 0.0, "xAG": 0.1, "PrgP": 10, "PrgC": 5, "Gls": 0, "Ast": 1},
        ])
        out = rate_players_0to10(df)
        # båda ska få en rating i [0,10]
        self.assertEqual(len(out), 2)
        self.assertTrue(out["player_rating"].between(0, 10).all())
        # rimligt att målskytt A har högre rating än B här
        a = out.loc[out["player_name"] == "A", "player_rating"].iloc[0]
        b = out.loc[out["player_name"] == "B", "player_rating"].iloc[0]
        self.assertGreater(a, b)


if __name__ == "__main__":
    unittest.main()
