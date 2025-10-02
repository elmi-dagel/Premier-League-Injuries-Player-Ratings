#  Premier League – Injuries & Player Ratings

A modular data pipeline + dashboard project that:  
- Fetches **FBref player stats** (saved HTML).  
- Fetches and processes **injury data**.  
- Calculates **weekly player ratings** (xG, xAG, goals, assists, progressive passes/carries).  
- Stores everything in **SQLite**, by ISO **year + week**.  
- Visualizes results in a **Streamlit dashboard**.  

The project was built to explore how demanding football data analytics can be, even when working with “simple” stats.  

---

##  Features  

- **Automated ETL pipeline** – run once per week to ingest data.  
- **Ratings model** – combines scoring, assists, expected metrics and progression.  
- **Weekly snapshots** – data stored per ISO year/week for trend analysis.  
- **Streamlit dashboard** – interactive view of top players, team injuries, trends, and CSV export.  
- **Fallback handling** – FBref tables hidden in HTML comments are parsed with BeautifulSoup.  

---

##  Tech  

- **Python** 3.11+  
- **SQLite** for storage  
- **Streamlit + Altair** for the dashboard  
- **BeautifulSoup + pandas** for HTML parsing  

---

##  Project structure  
---
pl_injuries/
├─ app.py # Streamlit dashboard
├─ external/fbref/ # Saved FBref HTML (players_latest.html)
├─ data/
│ └─ pl_injuries.sqlite # SQLite DB (created on first run)
├─ src/pl_injuries/
│ ├─ main.py # Runs the full pipeline
│ ├─ fbref_fetch.py # Import player stats (manual parser for HTML)
│ ├─ injuries_etl.py # Injury ETL pipeline
│ ├─ save_ratings_weekly.py # Calculate + save ratings
│ └─ export_latest.py # (Not used – export via dashboard instead)
└─ requirements.txt
---

## Tests

```bash
python -m unittest -q
# or, explicit discovery
python -m unittest discover -s tests -p "test_*.py" -v
```

If your runner doesn’t auto-discover, add an empty `tests/__init__.py`.

---

## Database

- **File**: `data/pl_injuries.sqlite`
- **Table**: `pl_injuries_weekly`

Schema (simplified):

| column      | type    | notes                                              |
|-------------|---------|-----------------------------------------------------|
| id          | INTEGER | primary key (auto)                                  |
| player_id   | INTEGER | FPL player id                                       |
| player_name | TEXT    | full name                                           |
| team_name   | TEXT    | team name                                           |
| status      | TEXT    | `a` (available), `i` (injured), `d` (doubtful), `s` (suspended), `u/n` (unavailable/not in squad) |
| news        | TEXT    | short status text                                   |
| run_ts      | TEXT    | ISO8601 UTC timestamp                               |
| run_year    | INTEGER | ISO year                                            |
| run_week    | INTEGER | ISO week (1–53)                                     |

**Uniqueness**:  
`UNIQUE (player_id, run_year, run_week)` → same player in the same week is updated, not duplicated.

Example query (latest 20 rows):

```sql
SELECT player_name, team_name, status, substr(news,1,60) AS news, run_year, run_week
FROM pl_injuries_weekly
ORDER BY run_year DESC, run_week DESC, team_name, player_name
LIMIT 20;
```

---

## Usage  

### Run full pipeline  
```bash
python -m pl_injuries --force --debug


python -m pl_injuries.fbref_fetch --force --debug   # import FBref player stats
python -m pl_injuries.injuries_etl --debug          # load & process injury data
python -m pl_injuries.save_ratings_weekly --force   # save weekly ratings



## Start the dashboard 

streamlit run app.py


---

## Dashboard views

Top 10 players (by rating).

Injuries per team (bar chart).

Weekly trend (average rating per week).

Biggest climbers (week-to-week rating change).

Full player table (sortable + downloadable CSV).

---

### Known issues

FBref data – tables are hidden in HTML comments (<!-- ... -->), required manual parser.

Progressive passes/carries – often 0 due to limited FBref export.

Rating model –

Early version was too strict (most players 1–3/10).

After adjustments, sometimes too generous (many ~9/10).

Export_latest – module not used (replaced by CSV download in dashboard).


## Future improvements

Smarter rating model (position-adjusted, more metrics).

Extend to more FBref tables (passing, defensive, possession stats).

Automate data collection (scraping or APIs instead of manual HTML saves).

Apply ML models to predict starting XIs or rating progression.



## Design notes

Clarity first – separate modules for fetch, ETL, rating, dashboard.

Idempotent writes – weekly snapshots stored with (year, week).

Minimal external deps – only core data libraries (pandas, bs4, streamlit).

Transparency – known problems are logged, not hidden.


## Data source

FBref – Premier League Player Stats
 (saved HTML).

Fantasy Premier League API
 (for injuries).

Project is for educational purposes only – not affiliated with FBref or Premier League.


## ✅ Why this project?

Football analytics is booming, but even “simple” metrics (xG, assists, progressive passes) are surprisingly hard to handle due to data access, formatting issues, and complexity of the game.
This project demonstrates the challenges of building a working football data ETL and rating model, and provides a base for further exploration.