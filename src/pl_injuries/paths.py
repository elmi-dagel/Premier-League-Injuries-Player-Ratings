# src/pl_injuries/paths.py
# Samlad plats för alla kataloger/filer så att skript funkar oavsett var man kör ifrån.

from pathlib import Path

# Paketmapp: .../src/pl_injuries
PKG_DIR = Path(__file__).resolve().parent

# Projektrot: .../  (en nivå upp från src/)
PROJECT_ROOT = PKG_DIR.parent.parent

# Standardkataloger
DATA_DIR     = PROJECT_ROOT / "data"
EXTERNAL_DIR = PROJECT_ROOT / "external"
EXPORTS_DIR  = PROJECT_ROOT / "exports"
LOGS_DIR     = PROJECT_ROOT / "logs"

# Vanliga filer
DB_PATH = DATA_DIR / "pl_injuries.sqlite"

# Se till att katalogerna finns
for d in (DATA_DIR, EXTERNAL_DIR, EXPORTS_DIR, LOGS_DIR):
    d.mkdir(parents=True, exist_ok=True)
