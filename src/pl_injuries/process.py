# process.py
from datetime import datetime

# 'a'=available, 'd'=doubtful, 'i'=injured, 's'=suspended, 'u'/'n'=unavailable/not in squad
PROBLEM_STATUSES = {"i", "d", "s", "u", "n"}

def to_team_map(teams):
    return {t["id"]: t["name"] for t in teams}

def is_problem(player):
    # Problem = inte fullt tillgänglig ELLER har en news-text
    return (player.get("status") in PROBLEM_STATUSES) or bool(player.get("news"))

def transform(players, teams):
    """
    Filtrerar spelare med problem och lägger på run_year/run_week + tidsstämpel.
      Returnerar list[dict] färdiga att sparas i DB.
    """
    team_map = to_team_map(teams)
    now = datetime.utcnow()
    year, week, _ = now.isocalendar()

    out = []
    for p in players:
        if not is_problem(p):
            continue
        out.append({
            "player_id": int(p["id"]),
            "player_name": f"{p.get('first_name','')} {p.get('second_name','')}".strip(),
            "team_name": team_map.get(p.get("team"), ""),
            "status": p.get("status", ""),
            "news": p.get("news", ""),
            "run_ts": now.isoformat(timespec="seconds") + "Z",
            "run_year": int(year),
            "run_week": int(week),
        })
    return out
