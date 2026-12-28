"""Props recomendados por hit rate y matchup, sin mirar cuotas.

Dos señales simples y medibles:
  * hit rate: en cuántos de los últimos 8 partidos el jugador superó la línea (se mide con resultados reales);
  * matchup: cuánto concede la defensa rival, frente al promedio de la liga, a esa posición.
Recomienda "Más" o "Menos" solo cuando las señales apuntan al mismo lado. Es una guía de tendencias, no una
probabilidad: `backtest` (ver trends_backtest.py) mide cuánto han acertado.
"""
from __future__ import annotations

import pandas as pd

N_GAMES = 8
MIN_GAMES = 5
HIT_HI, HIT_LO = 0.625, 0.375        # 5 de 8 o más / 3 de 8 o menos
MATCH_HI, MATCH_LO = 1.08, 0.92      # la defensa concede 8 % más / menos que el promedio de la liga

# estadística → (columna en el historial por jugador, posiciones donde aplica)
STAT_COL = {"pass_yds": "pyds", "rush_yds": "ryds", "rush_att": "car", "rec": "rec", "rec_yds": "recyds"}
STAT_LABEL = {"pass_yds": "yardas por pase", "rush_yds": "yardas por tierra", "rush_att": "acarreos", "rec": "recepciones", "rec_yds": "yardas por recepción"}
MIN_LINE = {"pass_yds": 150, "rush_yds": 20, "rush_att": 6, "rec": 2.5, "rec_yds": 20}   # líneas más bajas = jugadores de poco uso (ruido)
GROUP_LABEL = {"QB": "pase", "RB": "carrera", "WR": "receptores (WR)", "TE": "tight ends (TE)", "RB_rec": "corredores (recepción)"}


def group_for(pos: str, stat: str) -> str | None:
    """Grupo de `defense_vs_position` que corresponde a este jugador y estadística."""
    if stat == "pass_yds":
        return "QB" if pos == "QB" else None
    if stat in ("rush_yds", "rush_att"):
        return "RB" if pos == "RB" else None
    if stat in ("rec", "rec_yds"):
        return {"WR": "WR", "TE": "TE", "RB": "RB_rec"}.get(pos)
    return None


def eligible(stat: str, line: float) -> bool:
    return line >= MIN_LINE.get(stat, 0)


def hit_rate(values, line: float) -> tuple[float | None, int, int]:
    """(proporción que superó la línea, partidos que la superaron, partidos válidos sin empate). Usa los últimos N."""
    v = [float(x) for x in list(values)[-N_GAMES:] if pd.notna(x)]
    over = sum(x > line for x in v)
    under = sum(x < line for x in v)
    n = over + under
    return (over / n if n >= MIN_GAMES else None), over, n


def side_hits(values, line: float, side: str) -> tuple[int, int]:
    """(partidos en que se habría cumplido `side`, partidos válidos sin empate)."""
    v = [float(x) for x in values if pd.notna(x)]
    over, under = sum(x > line for x in v), sum(x < line for x in v)
    return (over if side == "over" else under), over + under


def matchup(dvp: dict, opp: str, pos: str, stat: str) -> dict | None:
    g = group_for(pos, stat)
    d = (dvp.get(opp) or {}).get(g) if g else None
    if not d or not d.get("league"):
        return None
    return {"group": g, "ratio": d["allowed"] / d["league"], "rank": d["rank"], "n_teams": d["n"], "allowed": d["allowed"], "league": d["league"]}


def sign_hit(h: float | None) -> int:
    return 0 if h is None else (1 if h >= HIT_HI else -1 if h <= HIT_LO else 0)


def sign_match(ratio: float | None) -> int:
    return 0 if ratio is None else (1 if ratio >= MATCH_HI else -1 if ratio <= MATCH_LO else 0)


def recommend(h: float | None, ratio: float | None) -> tuple[str | None, str | None]:
    """(lado, fuerza). 'fuerte' = hit rate y matchup coinciden; no se recomienda si apuntan a lados contrarios."""
    sh, sm = sign_hit(h), sign_match(ratio)
    if sh and sh == sm:
        return ("over" if sh > 0 else "under"), "fuerte"
    return None, None


def build(players: list[dict], lines_of, pg: pd.DataFrame, dvp: dict, opp_of: dict, gidx_now: int, home_of: dict | None = None) -> list[dict]:
    """Recomendaciones de un partido. `lines_of(pid, stat)` → línea o None; `opp_of[team]` → rival."""
    out = []
    for p in players:
        if p.get("backup"):
            continue
        hist = pg[(pg["pid"] == p["pid"]) & (pg["gidx"] < gidx_now)].sort_values("gidx")
        for stat, col in STAT_COL.items():
            line = lines_of(p["pid"], stat)
            if line is None or not eligible(stat, line) or group_for(p["pos"], stat) is None or col not in hist:
                continue
            h, over, n = hit_rate(hist[col].tail(N_GAMES), line)
            m = matchup(dvp, opp_of.get(p["team"]), p["pos"], stat)
            side, strength = recommend(h, m["ratio"] if m else None)
            if side is None:
                continue
            hits = over if side == "over" else n - over
            hv, nv = side_hits(hist[hist["opp"] == opp_of.get(p["team"])][col].tail(5), line, side)      # historial contra este rival
            at_home = (home_of or {}).get(p["team"])
            vh, nh = (side_hits(hist[hist["home"] == bool(at_home)][col].tail(N_GAMES), line, side) if at_home is not None else (0, 0))
            out.append({"pid": p["pid"], "name": p["name"], "pos": p["pos"], "team": p["team"], "opp": opp_of.get(p["team"]), "stat": stat,
                        "line": line, "side": side, "strength": strength, "hits": hits, "n": n, "hit_rate": round(hits / n, 3),
                        "ratio": round(m["ratio"], 3), "rank": m["rank"], "n_teams": m["n_teams"], "group": m["group"],
                        "p_active": p.get("p_active"),
                        "vs_opp": {"hits": hv, "n": nv} if nv else None,
                        "venue": {"hits": vh, "n": nh, "home": bool(at_home)} if nh else None})
    out.sort(key=lambda r: (-(r["hit_rate"] - 0.5) * 2 - abs(r["ratio"] - 1) * 2))
    return out
