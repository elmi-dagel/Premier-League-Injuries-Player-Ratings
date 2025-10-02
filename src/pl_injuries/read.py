# read.py
import requests

FPL_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"

def fetch_players_and_teams():
    """
    Hämtar publikt JSON från FPL (1 anrop).
    Returnerar: (players, teams).
    """
    resp = requests.get(
        FPL_URL,
        timeout=20,
        headers={"User-Agent": "yh-school-project-injuries/1.0 (+education)"}
    )
    resp.raise_for_status()
    data = resp.json()
    return data["elements"], data["teams"]
