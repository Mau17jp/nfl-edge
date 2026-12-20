"""Distribuciones compactas de resultados, probabilidades de props/mercados y evaluación de picks.

La MISMA lógica está replicada en `web/app.js` (para líneas que el usuario escribe a mano en el iPhone). Los vectores de
prueba de `tests/test_picks.py` y `export_web.py` (campo `selfcheck`) permiten comprobar que ambas coinciden.
"""
from __future__ import annotations
import math
import numpy as np

from . import odds_math as OM
from . import risk as RK

COUNT_STATS = {"rec", "tgt", "rush_att", "pass_att", "cmp", "pass_td", "int", "any_td", "rush_td", "rec_td"}
YARD_STATS = {"rec_yds", "rush_yds", "pass_yds"}
QGRID = np.linspace(0, 1, 101)


# ----------------------------------------------------------------------------- distribuciones
def make_dist(arr: np.ndarray, stat: str) -> dict:
    """arr: valores simulados (condicionados a que el jugador juegue)."""
    arr = np.asarray(arr, float)
    d = {"mean": round(float(arr.mean()), 3), "sd": round(float(arr.std()), 3)}
    if stat in YARD_STATS:
        d["q"] = [round(float(x), 1) for x in np.quantile(np.rint(arr), QGRID)]
    else:
        a = np.rint(arr).astype(int)
        hi = int(min(a.max(), np.quantile(a, 0.9995)) + 1)
        pmf = np.bincount(np.clip(a, 0, hi), minlength=hi + 1) / len(a)
        d["pmf"] = [round(float(x), 5) for x in pmf]
    return d


def _cdf_q(q: list[float], x: float) -> float:
    """P(X <= x) con interpolación lineal sobre la curva de cuantiles (101 puntos)."""
    q = np.asarray(q, float)
    if x < q[0]:
        return 0.0
    if x >= q[-1]:
        return 1.0
    i = int(np.searchsorted(q, x, side="right"))      # q[i-1] <= x < q[i]
    lo, hi = q[i - 1], q[i]
    frac = (x - lo) / (hi - lo) if hi > lo else 0.0
    return float((i - 1 + frac) / 100.0)


def over_push(dist: dict, line: float, shift: float = 0.0) -> tuple[float, float]:
    """(P(más de la línea), P(exactamente la línea)). `shift`: escala la media del modelo (1+shift) para sensibilidad."""
    if shift:
        line = line / (1.0 + shift)
        push_ok = False
    else:
        push_ok = abs(line - round(line)) < 1e-9
    if "pmf" in dist:
        pmf = dist["pmf"]
        k0 = math.floor(line + 1e-12)
        over = float(sum(pmf[k] for k in range(len(pmf)) if k > line + 1e-12))
        push = float(pmf[int(round(line))]) if push_ok and 0 <= round(line) < len(pmf) else 0.0
        return over, push
    q = dist["q"]
    if push_ok:
        over = 1 - _cdf_q(q, line + 0.5)
        push = _cdf_q(q, line + 0.5) - _cdf_q(q, line - 0.5)
    else:
        over = 1 - _cdf_q(q, math.floor(line) + 0.5) if not shift else 1 - _cdf_q(q, line)
        push = 0.0
    return float(over), float(max(push, 0.0))


def dist_from_json_selfcheck(dist: dict, lines: list[float]) -> list[list[float]]:
    return [[round(x, 4) for x in over_push(dist, L)] for L in lines]


# ----------------------------------------------------------------------------- pick de prop
NO_ANCHOR_ALERT = "Sin línea de mercado de referencia: la probabilidad no está ajustada (el modelo tiende a exagerar)."
CAL_UNCERTAINTY = 0.035      # incertidumbre del propio ajuste frente al mercado (±3,5 puntos de probabilidad)


M_CLIP = 1.1                 # = logit(0,75): más desacuerdo con el mercado no aumentó el acierto en partidos pasados
EXTREME = 0.80
EXTREME_ALERT = ("El modelo discrepa demasiado del mercado. En partidos pasados esos casos acertaron cerca de la mitad: "
                 "suele faltar un dato (lesión, cambio de rol).")


def _logit(p: float) -> float:
    p = min(max(p, 0.005), 0.995)
    return float(np.log(p / (1 - p)))


def anchored_over(dist: dict, line: float, anchor: float, cal: dict, shift: float = 0.0) -> tuple[float, float]:
    """(P(más), P(push)) moderadas: en la línea de mercado `anchor`, logit(p) = a + b·logit(modelo); al moverse a otra
    línea se conserva la forma del modelo. `shift` (incertidumbre del modelo) también se modera con b."""
    o0, pu0 = over_push(dist, anchor)
    m0 = _logit(o0 / max(1 - pu0, 1e-9))
    o, pu = over_push(dist, line)
    m = _logit(o / max(1 - pu, 1e-9))
    z = cal["a"] + cal["b"] * min(max(m0, -M_CLIP), M_CLIP) + (m - m0)
    if shift:
        o2, _ = over_push(dist, line, shift=shift)
        z += cal["b"] * (_logit(o2) - m)
    return (1 / (1 + np.exp(-z))) * (1 - pu), pu


def evaluate_prop(dist: dict, stat: str, line: float, side: str, odds_dec: float, conf_score: float,
                  p_novig_market: float | None = None, anchor: float | None = None, cal: dict | None = None) -> dict:
    """side: 'over' | 'under'. Devuelve probabilidades, EV push-aware, margen de error y recomendación."""
    margin = RK.MODEL_ERROR_MARGIN.get(stat, 0.10)
    anchored = cal is not None and anchor is not None
    ov, pu = anchored_over(dist, line, anchor, cal) if anchored else over_push(dist, line)
    p_win = ov if side == "over" else 1 - ov - pu
    # sensibilidad: ¿qué pasa si la media del modelo está equivocada por ± margen?
    ps = []
    for sh in (-margin, margin):
        o2, _ = anchored_over(dist, line, anchor, cal, shift=sh) if anchored else over_push(dist, line, shift=sh)
        ps.append(o2 if side == "over" else 1 - o2)
    p_lo = min(ps + [p_win] + ([p_win - CAL_UNCERTAINTY] if anchored else []))
    s = OM.pick_summary(p_win, odds_dec, pu, p_novig_market)
    ev_lo = OM.ev(p_lo, odds_dec, pu)
    rec = RK.recommend(p_win=p_win, p_lo=p_lo, ev=s["ev"], ev_lo=ev_lo, edge=s["edge"], margin_err=margin * 0.5,
                       conf=conf_score, p_push=pu)
    if anchored:
        o0, pu0 = over_push(dist, anchor)
        m_over = o0 / max(1 - pu0, 1e-9)
        if max(m_over, 1 - m_over) >= EXTREME:
            rec["alertas"].append(EXTREME_ALERT)
            if rec["tier"] in ("VALOR POSIBLE", "VIGILAR"):
                rec["tier"], rec["motivo"] = "NO BET", EXTREME_ALERT
    if cal is not None and not anchored:
        rec["alertas"].append(NO_ANCHOR_ALERT)
        if rec["tier"] in ("VALOR POSIBLE", "VIGILAR"):
            rec["tier"], rec["motivo"] = "NO BET", NO_ANCHOR_ALERT
    rec["alertas"].append("Ventaja no demostrada con momios reales: frente a líneas de cierre el modelo acierta apenas un poco mejor que una moneda.")
    s.update({"p_lo": p_lo, "ev_lo": ev_lo, "error_margin": margin, "semaforo": RK.traffic_light(p_win), **rec,
              "side": side, "line": line})
    return s


# ----------------------------------------------------------------------------- mercados de partido
def margin_total_pmf(home_pts: np.ndarray, away_pts: np.ndarray, key_mult: dict | None = None):
    """PMF enteras de margen (local-visitante) y total con reponderación por números clave (3, 6, 7, 10, 14...)."""
    m = (home_pts - away_pts).astype(int)
    t = (home_pts + away_pts).astype(int)
    mv = np.arange(-60, 61)
    pm = np.bincount(np.clip(m, -60, 60) + 60, minlength=121).astype(float)
    if key_mult:
        w = np.array([key_mult.get(int(abs(v)), 1.0) if v != 0 else 1.0 for v in mv])
        pm = pm * w
    pm /= pm.sum()
    pm = _resolve_ties(pm)
    pt = np.bincount(np.clip(t, 0, 110), minlength=111).astype(float)
    pt /= pt.sum()
    return pm, pt


TIE_RATE = 0.003      # frecuencia real de empates en la NFL (~0.3 %)


def _resolve_ties(pm: np.ndarray) -> np.ndarray:
    """La simulación redondea marcadores continuos y deja ~2-3 % de empates; en la NFL casi todo empate se resuelve en
    tiempo extra. El exceso de masa en margen 0 se reparte entre ganar/perder por gol de campo (±3, 60 %), TD+punto (±7, 25 %)
    y TD sin punto extra (±6, 15 %), según la proporción local/visitante del resto de la distribución."""
    pm = pm.copy()
    excess = pm[60] - TIE_RATE
    if excess <= 0:
        return pm
    pm[60] = TIE_RATE
    ph = pm[61:].sum() / max(pm[61:].sum() + pm[:60].sum(), 1e-9)
    for k, w in ((3, 0.60), (7, 0.25), (6, 0.15)):
        pm[60 + k] += excess * w * ph
        pm[60 - k] += excess * w * (1 - ph)
    return pm / pm.sum()


def spread_probs(pm: np.ndarray, home_line: float) -> tuple[float, float, float]:
    """(P(local cubre), P(visitante cubre), P(push)). home_line = hándicap del local (-3.5 si es favorito por 3.5)."""
    mv = np.arange(-60, 61)
    v = mv + home_line
    pw = float(pm[v > 1e-9].sum()); pl = float(pm[v < -1e-9].sum()); pp = float(pm[np.abs(v) <= 1e-9].sum())
    return pw, pl, pp


def total_probs(pt: np.ndarray, line: float) -> tuple[float, float, float]:
    tv = np.arange(0, 111)
    po = float(pt[tv > line + 1e-9].sum()); pu = float(pt[tv < line - 1e-9].sum()); pp = float(pt[np.abs(tv - line) <= 1e-9].sum())
    return po, pu, pp


def moneyline_probs(pm: np.ndarray) -> tuple[float, float, float]:
    mv = np.arange(-60, 61)
    return float(pm[mv > 0].sum()), float(pm[mv < 0].sum()), float(pm[mv == 0].sum())


def game_market_pick(name: str, p_win: float, p_push: float, odds_dec: float, p_mkt_novig: float | None,
                     conf: float, market_proven: bool = False, margin_err: float = 0.03) -> dict:
    s = OM.pick_summary(p_win, odds_dec, p_push, p_mkt_novig)
    p_lo = p_win - margin_err
    ev_lo = OM.ev(p_lo, odds_dec, p_push)
    rec = RK.recommend(p_win=p_win, p_lo=p_lo, ev=s["ev"], ev_lo=ev_lo, edge=s["edge"], margin_err=margin_err, conf=conf,
                       p_push=p_push, market_proven=market_proven)
    s.update({"mercado": name, "p_lo": p_lo, "ev_lo": ev_lo, "semaforo": RK.traffic_light(p_win), **rec})
    return s
