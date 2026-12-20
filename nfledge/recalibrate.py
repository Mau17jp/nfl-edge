"""Corrección del sesgo de las distribuciones de jugadores, aprendida del backtest.

Idea: en el backtest guardamos el PIT de cada caso, u = F_modelo(resultado real). Si el modelo estuviera calibrado, los u
serían uniformes. No lo son en recepciones y carreras (el resultado real cae demasiado a menudo por encima de la mediana).
La distribución corregida es F(x) = G(F_modelo(x)), con G = distribución empírica de los u. Sobre las simulaciones se aplica
como un cambio de cuantiles que conserva el orden (y por tanto las correlaciones para parlays).

G se aprende por estadística y por nivel de volumen proyectado, solo con jugadores con rol (los mismos filtros del backtest).
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as CFG
from .props_backtest import ROLE_MIN

FILE = CFG.MODELS / "recalibration.json"
STATS = ("rec", "rec_yds", "tgt", "rush_att", "rush_yds")     # en pase no se observó el sesgo
GRID = np.linspace(0, 1, 101)
SIM_KEY = {"rec": "rec", "rec_yds": "rec_yds", "tgt": "tgt", "rush_att": "rush_att", "rush_yds": "rush_yds"}


def fit(rows: pd.DataFrame, n_tiers: int = 3) -> dict:
    """rows: salida del backtest (columnas stat, mean, pit)."""
    out = {}
    for stat in STATS:
        d = rows[rows["stat"] == stat]
        if len(d) < 300 * n_tiers:
            continue
        edges = np.quantile(d["mean"], np.linspace(0, 1, n_tiers + 1))[1:-1]
        tier = np.searchsorted(edges, d["mean"].to_numpy(), side="right")
        out[stat] = {"centers": [round(float(np.median(d["mean"].to_numpy()[tier == t])), 4) for t in range(n_tiers)],
                     "maps": [[round(float(v), 5) for v in np.quantile(d["pit"].to_numpy()[tier == t], GRID)] for t in range(n_tiers)],
                     "n": [int((tier == t).sum()) for t in range(n_tiers)]}
    return out


def pit_map(cal: dict, stat: str, mean: float) -> np.ndarray | None:
    """G^-1 (101 puntos) que corresponde a esta estadística y volumen; None si no se corrige."""
    c = cal.get(stat)
    if not c:
        return None
    # interpolación entre niveles: sin saltos cuando un jugador cambia un poco de volumen (p. ej. en escenarios)
    m = np.asarray(c["maps"])
    return np.array([np.interp(mean, c["centers"], m[:, k]) for k in range(m.shape[1])])


def remap(x: np.ndarray, ginv: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Cambia cada valor por el cuantil corregido de su misma posición: x' = F^-1(G^-1(rango(x)))."""
    n = len(x)
    order = np.lexsort((rng.random(n), x))                  # empates al azar
    u = (np.arange(n) + 0.5) / n
    p = np.interp(u, GRID, ginv)
    xs = x[order]
    out = np.empty_like(x)
    out[order] = xs[np.minimum((p * n).astype(int), n - 1)]
    return out


def load(path: Path | None = None) -> dict:
    try:
        return json.loads((path or FILE).read_text())["stats"]
    except Exception:
        return {}


def save(rows: pd.DataFrame, path: Path | None = None) -> dict:
    out = {"stats": fit(rows), "seasons": sorted(int(s) for s in rows["season"].unique()), "rows": int(len(rows))}
    target = path or FILE
    try:
        out["market"] = json.loads(target.read_text())["market"]     # lo actualiza market_check
    except Exception:
        pass
    target.write_text(json.dumps(out))
    return out


def load_market(path: Path | None = None) -> dict | None:
    """{a, b, ...} para moderar probabilidades frente a una línea de mercado (ver market_check.py)."""
    try:
        return json.loads((path or FILE).read_text())["market"]
    except Exception:
        return None


def apply_to_side(sim_side: dict, players: pd.DataFrame, cal: dict, rng: np.random.Generator) -> list[tuple[str, str]]:
    """Corrige en sitio las simulaciones de un equipo (solo las que el jugador juega). Devuelve los (pid, stat) corregidos."""
    done = []
    if not cal:
        return done
    for r in players.itertuples():
        act = sim_side.get(f"{r.pid}|active")
        if act is None:
            continue
        act = act.astype(bool)
        if act.sum() < 200 or r.g_eff < 2:
            continue
        for stat in STATS:
            bn, thr = ROLE_MIN[stat]
            arr = sim_side.get(f"{r.pid}|{SIM_KEY[stat]}")
            if arr is None or not getattr(r, bn) >= thr:
                continue
            x = arr[act]
            ginv = pit_map(cal, stat, float(x.mean()))
            if ginv is None:
                continue
            new = arr.astype(float).copy()
            new[act] = remap(x.astype(float), ginv, rng)
            sim_side[f"{r.pid}|{SIM_KEY[stat]}"] = new.astype(arr.dtype)
            done.append((r.pid, stat))
    return done
