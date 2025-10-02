# main.py
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
# Kör alltid med den aktiva tolk som startade main.py (portabelt för lärare/GitHub)
PY = sys.executable

def run_step(title: str, cmd: list[str], ok_if_any_returncode: bool = False) -> None:
    """Kör ett delsteg och skriv ut stdout/stderr. 
    Om ok_if_any_returncode=True accepterar vi alla exitkoder (visar dem i loggen)."""
    print(f"\n=== {title} ===")
    print("> " + " ".join([PY] + cmd))
    proc = subprocess.run([PY] + cmd, capture_output=True, text=True)
    if proc.stdout:
        print(proc.stdout.strip())
    if proc.stderr:
        print(proc.stderr.strip(), file=sys.stderr)
    if ok_if_any_returncode:
        # Visa exitkoden men fäll inte
        rc = proc.returncode if proc.returncode is not None else -1
        print(f"[OK] {title} (exit {rc})")
        return
    else:
        if proc.returncode != 0:
            print(f"[FAIL] {title} (exit {proc.returncode})")
            sys.exit(proc.returncode)
        else:
            print(f"[OK] {title}")

def parse_args():
    p = argparse.ArgumentParser(description="Orkestrera hela pipelinen.")
    p.add_argument("--debug", action="store_true", help="Skicka --debug till relevanta steg.")
    p.add_argument("--force", action="store_true", help="Skicka --force till fbref_fetch för att skriva om veckans rader.")
    p.add_argument("--min-minutes", type=int, default=None, help="Exportera även en filtrerad CSV med denna minutgräns.")
    p.add_argument("--skip-injuries", action="store_true", help="Hoppa över injuries-ETL.")
    p.add_argument("--skip-export", action="store_true", help="Hoppa över export-steget.")
    return p.parse_args()

def main() -> int:
    args = parse_args()

    # 1) FBref → råtabell (acceptera ALLA exit-koder: scriptet returnerar antal rader)
    fbref_cmd = ["-m", "pl_injuries.fbref_fetch"]
    if args.debug:
        fbref_cmd.append("--debug")
    if args.force:
        fbref_cmd.append("--force")
    run_step("FBref → raw player stats", fbref_cmd, ok_if_any_returncode=True)

    # 2) Injuries-ETL
    if not args.skip_injuries:
        inj_cmd = ["-m", "pl_injuries.injuries_etl"]
        if args.debug:
            inj_cmd.append("--debug")
        run_step("Injuries ETL", inj_cmd, ok_if_any_returncode=False)
    else:
        print("\n[SKIP] Injuries ETL")

    # 3) Spara veckans PlayerRating (returnerar också antal rader → acceptera ALLA exit-koder)
    rate_cmd = ["-m", "pl_injuries.save_ratings_weekly"]
    if args.debug:
        rate_cmd.append("--debug")
    run_step("Save weekly ratings", rate_cmd, ok_if_any_returncode=True)

    # 4) Exportera CSV (full + ev. min-minutes)
    if not args.skip_export:
        exp_cmd = ["-m", "pl_injuries.export_latest"]
        if args.debug:
            exp_cmd.append("--debug")
        run_step("Export latest (full)", exp_cmd, ok_if_any_returncode=False)

        if args.min_minutes is not None:
            expm_cmd = ["-m", "pl_injuries.export_latest", "--min-minutes", str(args.min_minutes)]
            if args.debug:
                expm_cmd.append("--debug")
            run_step(f"Export latest (min {args.min_minutes})", expm_cmd, ok_if_any_returncode=False)
    else:
        print("\n[SKIP] Export latest")

    print("\n=== Pipeline klar ===")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

