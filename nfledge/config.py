"""Configuración central. Lee variables de entorno (y de un archivo .env si existe)."""
from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache"          # descargas crudas (no se sube a GitHub)
OUT = DATA / "out"              # salidas intermedias del pipeline
WEB = ROOT / "web"
WEB_DATA = WEB / "data"         # JSON que consume la app
LEDGER = ROOT / "ledger"        # registro permanente de predicciones (se sube a GitHub)
MODELS = DATA / "models"
for _p in (CACHE, OUT, WEB_DATA, LEDGER, MODELS):
    _p.mkdir(parents=True, exist_ok=True)


def _load_dotenv() -> None:
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

FIRST_SEASON = 2018                       # historial usado para entrenar
ODDS_API_KEY = os.environ.get("ODDS_API_KEY", "").strip()
ODDS_MONTHLY_BUDGET = int(os.environ.get("ODDS_MONTHLY_BUDGET", "400") or 400)
ODDS_BOOKMAKERS = [b.strip() for b in os.environ.get("ODDS_BOOKMAKERS", "").split(",") if b.strip()]
N_SIMS = int(os.environ.get("N_SIMS", "20000") or 20000)
N_SIMS_STORED = 4000                      # simulaciones conjuntas que se guardan para parlays
RANDOM_SEED = 20260101
APP_NAME = "Zona Edge"
