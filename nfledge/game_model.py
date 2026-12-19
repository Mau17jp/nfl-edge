"""Modelo de partidos: margen (spread), total, probabilidad de victoria.

Dos variantes, siempre evaluadas walk-forward (entrena con el pasado, predice el futuro):
  * "puro": solo usa estadísticas y contexto (nunca mira el mercado).
  * "mercado": añade la línea de cierre como variable → muestra cuánto aporta el modelo sobre el mercado.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# ------------------------------------------------------------------------------------ características
COMPONENTS = ["pass", "rush", "sr", "pts", "plays", "proe", "st", "sack"]


def _expect(E: dict, metric: str, team: str, opp: str, qb: str | None = None) -> float:
    e = E.get(metric)
    if e is None:
        return np.nan
    v = e.mu + e.off.get(team, 0.0) - e.deff.get(opp, 0.0)
    if qb is not None and qb in e.qb:
        v += e.qb[qb]
    return v


def build_game_table(ctx: pd.DataFrame, effects: dict, elo: pd.DataFrame) -> pd.DataFrame:
    """Una fila por partido con características PRE-partido (home perspective)."""
    rows = []
    elo_ix = elo.set_index("game_id")
    for r in ctx.itertuples():
        E = effects.get((int(r.season), int(r.week)))
        if E is None:
            continue
        d = {"game_id": r.game_id}
        for m in COMPONENTS:
            qbh = r.home_qb_id if m == "pass" else None
            qba = r.away_qb_id if m == "pass" else None
            d[f"h_{m}"] = _expect(E, m, r.home_team, r.away_team, qbh)
            d[f"a_{m}"] = _expect(E, m, r.away_team, r.home_team, qba)
        ep = E["pass"]
        d["h_qb_eff"] = ep.qb.get(r.home_qb_id, 0.0) if isinstance(r.home_qb_id, str) else 0.0
        d["a_qb_eff"] = ep.qb.get(r.away_qb_id, 0.0) if isinstance(r.away_qb_id, str) else 0.0
        d["h_qb_n"] = ep.qb_n.get(r.home_qb_id, 0.0) if isinstance(r.home_qb_id, str) else 0.0
        d["a_qb_n"] = ep.qb_n.get(r.away_qb_id, 0.0) if isinstance(r.away_qb_id, str) else 0.0
        # componentes "sin QB" para interpretar
        d["h_off_pass"] = ep.off.get(r.home_team, 0.0)
        d["a_off_pass"] = ep.off.get(r.away_team, 0.0)
        d["h_def_pass"] = ep.deff.get(r.home_team, 0.0)
        d["a_def_pass"] = ep.deff.get(r.away_team, 0.0)
        er = E["rush"]
        d["h_off_rush"] = er.off.get(r.home_team, 0.0)
        d["a_off_rush"] = er.off.get(r.away_team, 0.0)
        d["h_def_rush"] = er.deff.get(r.home_team, 0.0)
        d["a_def_rush"] = er.deff.get(r.away_team, 0.0)
        eh = elo_ix.loc[r.game_id]
        d["elo_diff"] = eh.elo_home - eh.elo_away + (0 if r.neutral else 48)
        rows.append(d)
    g = pd.DataFrame(rows)
    g = ctx.merge(g, on="game_id", how="inner")
    g = _add_derived(g)
    return g


def _add_derived(g: pd.DataFrame) -> pd.DataFrame:
    g = g.copy()
    for m in ("pass", "rush", "sr", "pts", "st", "sack", "proe"):
        g[f"d_{m}"] = g[f"h_{m}"] - g[f"a_{m}"]
    g["s_plays"] = g["h_plays"] + g["a_plays"]
    g["s_pts"] = g["h_pts"] + g["a_pts"]
    g["s_pass"] = g["h_pass"] + g["a_pass"]
    g["s_rush"] = g["h_rush"] + g["a_rush"]
    g["s_sr"] = g["h_sr"] + g["a_sr"]
    g["hfa_flag"] = (~g["neutral"]).astype(int)
    g["div"] = g["div_game"].fillna(0).astype(int)
    g["travel_diff"] = (g["away_travel_km"] - g["home_travel_km"]) / 1000.0
    g["tz_away_east"] = g["away_tz_shift"].clip(-3, 3)
    g["alt_home"] = ((g["alt_ft"] > 4000) & (~g["neutral"])).astype(int)
    rc = g["roof_closed"].fillna(0).clip(0, 1)           # prob. de techo cerrado (1 = domo)
    out_w = 1 - rc
    temp = g["wx_temp"] if "wx_temp" in g else g["temp"]
    wind = g["wx_wind"] if "wx_wind" in g else g["wind"]
    miss = (temp.isna() | wind.isna()) & (rc < 0.5)       # sin dato de clima exterior → se imputará neutro
    g["cold"] = (out_w * np.clip(45 - temp, 0, 40)).where(~miss, np.nan)
    g["hot"] = (out_w * np.clip(temp - 80, 0, 25)).where(~miss, np.nan)
    g["windy"] = (out_w * np.clip(wind - 10, 0, 25)).where(~miss, np.nan)
    if "wx_precip" in g:
        g["rain"] = (out_w * np.clip(g["wx_precip"], 0, 1.5)).where(~miss, np.nan)
        g["snow"] = (out_w * np.clip(g["wx_snow"], 0, 5)).where(~miss, np.nan)
    return g


FEATURE_SETS = {
    "base": ["d_pass", "d_rush", "d_sr", "d_pts", "elo_diff", "hfa_flag"],
    "full": ["d_pass", "d_rush", "d_sr", "d_pts", "d_st", "d_sack", "d_proe", "elo_diff", "hfa_flag",
             "rest_diff", "short_week_home", "short_week_away", "bye_home", "bye_away", "div",
             "travel_diff", "tz_away_east", "alt_home", "cold", "windy", "surface_turf", "primetime"],
}
TOTAL_SETS = {
    "base": ["s_pts", "s_plays", "s_pass", "s_rush", "s_sr"],
    "full": ["s_pts", "s_plays", "s_pass", "s_rush", "s_sr", "h_pts", "a_pts", "h_plays", "a_plays", "roof_closed",
             "cold", "hot", "windy", "alt_home", "surface_turf", "div", "primetime", "is_thu", "short_week_home",
             "short_week_away", "bye_home", "bye_away"],
}


def _make_model(kind: str, alpha: float = 40.0):
    if kind == "ridge":
        return make_pipeline(SimpleImputer(strategy="constant", fill_value=0.0), StandardScaler(), Ridge(alpha=alpha))
    if kind == "gbm":
        return HistGradientBoostingRegressor(max_depth=3, learning_rate=0.04, max_iter=180, min_samples_leaf=40,
                                             l2_regularization=5.0, random_state=7)
    raise ValueError(kind)


def walk_forward(g: pd.DataFrame, target: str, feats: list[str], kind: str = "ridge", alpha: float = 40.0,
                 start_season: int = 2020, min_train: int = 400, include_unplayed: bool = True,
                 sample_decay: float | None = None) -> pd.Series:
    """Predicción fuera de muestra: para cada (season, week) entrena solo con partidos jugados antes."""
    pred = pd.Series(np.nan, index=g.index)
    g = g.sort_values(["season", "week"])
    played = g["played"] & g[target].notna()
    for (s, w), idx in g.groupby(["season", "week"]).groups.items():
        if s < start_season:
            continue
        gidx = s * 30 + w
        tr = g[played & (g["gidx"] < gidx)]
        if len(tr) < min_train:
            continue
        te = g.loc[idx]
        if not include_unplayed:
            te = te[te["played"]]
        m = _make_model(kind, alpha)
        sw = None
        if sample_decay:
            sw = 0.5 ** ((gidx - tr["gidx"].to_numpy()) / sample_decay)
        if kind == "ridge":
            m.fit(tr[feats], tr[target], ridge__sample_weight=sw)
        else:
            m.fit(tr[feats], tr[target], sample_weight=sw)
        pred.loc[te.index] = m.predict(te[feats])
    return pred


def fit_final(g: pd.DataFrame, target: str, feats: list[str], kind: str = "ridge", alpha: float = 40.0,
              upto_gidx: float | None = None):
    played = g["played"] & g[target].notna()
    tr = g[played & (g["gidx"] < upto_gidx)] if upto_gidx else g[played]
    m = _make_model(kind, alpha)
    m.fit(tr[feats], tr[target])
    return m


# ------------------------------------------------------------------------------------ probabilidades
def p_cover_normal(mu: float, sigma: float, line_home: float) -> float:
    """P(margen_local > -línea_local) con margen ~ N(mu, sigma). `line_home` = handicap del local (ej. -3.5)."""
    return float(1 - norm.cdf((-line_home - mu) / sigma))


def metrics_binary(p: np.ndarray, y: np.ndarray) -> dict:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return {
        "n": int(len(p)),
        "accuracy": float(((p > 0.5) == (y > 0.5)).mean()),
        "brier": float(np.mean((p - y) ** 2)),
        "logloss": float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))),
    }
