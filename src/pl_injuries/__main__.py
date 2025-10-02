# __main__.py
# Gör att `python -m pl_injuries` kör pipeline (main.py).

from .main import main

if __name__ == "__main__":
    raise SystemExit(main())
