"""Ratings de equipos ajustados por rival (ridge ponderado por recencia) y Elo.

Para cada métrica m (EPA por dropback, EPA por acarreo, success rate, puntos, jugadas, PROE, ...):

    y[i vs j] = mu + ataque[i] - defensa[j] + (QB[i] solo en pase) + hfa*local

Se ajusta con regresión ridge ponderada. Cada observación pesa 0.5^(edad/half_life) × (nº de jugadas).
La edad se mide en semanas (incluye el receso) y por eso los ratings regresan hacia la media entre
temporadas sin necesidad de pesos manuales.

Todo se calcula "walk-forward": los ratings de la semana W solo usan partidos jugados antes de W.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
import pandas as pd

# metric -> (columna objetivo, columna peso o None, ¿lleva QB?)
SPECS: dict[str, tuple[str, str | None, bool]] = {
    "pass": ("off_ng_epa_pass", "off_ng_n_db", True),
    "rush": ("off_ng_epa_rush", "off_ng_n_rush", False),
    "sr": ("off_ng_sr", "off_ng_n_plays", False),
    "pts": ("pts_for", None, False),
    "plays": ("off_tot_plays", None, False),
    "proe": ("off_ng_proe", "off_ng_n_plays", False),
    "st": ("off_st_epa", None, False),
    "sack": ("off_sack_rate_all", "off_ng_n_db", False),
    "ypdb": ("off_ypdb", "off_tot_db", True),
    "ypc": ("off_ypc", "off_n_rush_tot", False),
}

DEFAULT_PARAMS = {
    "half_life": 10.0,           # semanas
    "alpha_team": 30.0,          # penalización ridge de ataque/defensa (en "partidos equivalentes")
    "alpha_qb": 15.0,            # penalización del efecto QB (mayor = más regresión a 0)
    "alpha_overrides": {"st": 60.0, "pts": 10.0, "plays": 14.0},
}


@dataclass
class Effects:
    mu: float
    hfa: float
    off: dict[str, float]
    deff: dict[str, float]
    qb: dict[str, float] = field(default_factory=dict)
    qb_n: dict[str, float] = field(default_factory=dict)     # observaciones ponderadas por QB (tamaño de muestra)


def _design(df: pd.DataFrame, teams: list[str], qbs: list[str], with_qb: bool):
    tix = {t: i for i, t in enumerate(teams)}
    n = len(df)
    nt = len(teams)
    ncol = 2 * nt + (len(qbs) if with_qb else 0) + 1
    X = np.zeros((n, ncol))
    ti = df["team"].map(tix).to_numpy()
    oi = df["opp"].map(tix).to_numpy()
    X[np.arange(n), ti] = 1.0
    X[np.arange(n), nt + oi] = -1.0
    if with_qb:
        qix = {q: i for i, q in enumerate(qbs)}
        qi = df["qb_id"].map(qix)
        m = qi.notna().to_numpy()
        X[np.arange(n)[m], 2 * nt + qi[m].astype(int).to_numpy()] = 1.0
    X[:, -1] = np.where(df["home"].to_numpy() == 1, 1.0, 0.0) - np.where(df["home"].to_numpy() == 0, 1.0, 0.0)
    return X, tix


def fit_effects(train: pd.DataFrame, now_gidx: float, metric: str, params: dict | None = None) -> Effects:
    p = {**DEFAULT_PARAMS, **(params or {})}
    ycol, wcol, with_qb = SPECS[metric]
    df = train[train[ycol].notna()].copy()
    teams = sorted(set(train["team"]) | set(train["opp"]))
    if len(df) < 50:
        return Effects(0.0, 0.0, {t: 0.0 for t in teams}, {t: 0.0 for t in teams})
    age = (now_gidx - df["gidx"].to_numpy()).clip(min=0)
    tw = 0.5 ** (age / p["half_life"])
    ow = df[wcol].to_numpy().astype(float) if wcol else np.ones(len(df))
    ow = ow / np.nanmean(ow)
    w = tw * ow
    w = np.nan_to_num(w, nan=0.0)
    qbs = sorted(df["qb_id"].dropna().unique().tolist()) if with_qb else []
    X, tix = _design(df, teams, qbs, with_qb)
    y = df[ycol].to_numpy().astype(float)
    # centrar y con media ponderada → mu
    mu = float(np.average(y, weights=w))
    yc = y - mu
    nt = len(teams)
    a_team = p["alpha_overrides"].get(metric, p["alpha_team"])
    # el peso total medio por equipo ~ sum(w)/nt; ridge en la misma escala que sum(w*x^2)
    pen = np.full(X.shape[1], a_team, dtype=float)
    pen[-1] = 1e-6                                   # hfa sin penalizar
    if with_qb:
        pen[2 * nt: 2 * nt + len(qbs)] = p["alpha_qb"]
    A = X.T @ (X * w[:, None]) + np.diag(pen)
    b = X.T @ (w * yc)
    beta = np.linalg.solve(A, b)
    off = {t: float(beta[tix[t]]) for t in teams}
    deff = {t: float(beta[nt + tix[t]]) for t in teams}
    qb = {}
    qbn = {}
    if with_qb:
        base = 2 * nt
        for i, q in enumerate(qbs):
            qb[q] = float(beta[base + i])
            qbn[q] = float((X[:, base + i] * w).sum())
    return Effects(mu, float(beta[-1]), off, deff, qb, qbn)


def attach_qb(tgm: pd.DataFrame, ctx: pd.DataFrame) -> pd.DataFrame:
    """Añade qb_id (titular según calendario) a cada fila de team_games."""
    if "qb_id" in tgm.columns:
        return tgm
    m = pd.concat([
        ctx[["game_id", "home_team", "home_qb_id"]].rename(columns={"home_team": "team", "home_qb_id": "qb_id"}),
        ctx[["game_id", "away_team", "away_qb_id"]].rename(columns={"away_team": "team", "away_qb_id": "qb_id"}),
    ])
    out = tgm.merge(m, on=["game_id", "team"], how="left")
    return out


def add_sack_all(tgm: pd.DataFrame) -> pd.DataFrame:
    tgm = tgm.copy()
    tgm["off_sack_rate_all"] = tgm["off_ng_sack_rate"]
    return tgm


def walk_forward_effects(tgm: pd.DataFrame, ctx: pd.DataFrame, params: dict | None = None,
                         metrics: list[str] | None = None, first_season: int = 2018,
                         live_cutoff: pd.Timestamp | None = None) -> dict:
    """Devuelve {(season, week): {metric: Effects}} para toda semana con partidos desde first_season.

    Los ratings de (season, week) usan solo partidos con fecha < primer día de esa semana (o < live_cutoff
    si se pasa, para semanas en curso con partidos ya jugados)."""
    metrics = metrics or list(SPECS)
    tgm = add_sack_all(attach_qb(tgm, ctx))
    out: dict = {}
    wk = ctx[ctx["season"] >= first_season].groupby(["season", "week"])["gameday"].min().reset_index()
    for season, week, start in wk.itertuples(index=False):
        cutoff = start
        if live_cutoff is not None and pd.Timestamp(live_cutoff) > start:
            # semana en curso: puede usar partidos ya jugados de la misma semana
            games = ctx[(ctx.season == season) & (ctx.week == week)]
            if (~games["played"]).any():
                cutoff = pd.Timestamp(live_cutoff)
        train = tgm[tgm["gameday"] < cutoff]
        if len(train) < 100:
            continue
        gidx = season * 30 + week
        out[(int(season), int(week))] = {m: fit_effects(train, gidx, m, params) for m in metrics}
    return out


# ----------------------------------------------------------------------------- Elo
def compute_elo(ctx: pd.DataFrame, k: float = 20.0, hfa: float = 48.0, revert: float = 1 / 3) -> pd.DataFrame:
    """Elo estilo FiveThirtyEight con multiplicador por margen. Devuelve elo_pre local/visitante por partido."""
    rating: dict[str, float] = {}
    last_season = None
    rows = []
    for r in ctx.sort_values(["gameday", "gametime"]).itertuples():
        if r.season != last_season:
            for t in list(rating):
                rating[t] = rating[t] * (1 - revert) + 1500 * revert
            last_season = r.season
        h, a = r.home_team, r.away_team
        eh, ea = rating.get(h, 1500.0), rating.get(a, 1500.0)
        rows.append((r.game_id, eh, ea))
        if not r.played:
            continue
        hf = 0.0 if r.neutral else hfa
        diff = eh + hf - ea
        exp_h = 1 / (1 + 10 ** (-diff / 400))
        mov = r.home_score - r.away_score
        res = 1.0 if mov > 0 else 0.0 if mov < 0 else 0.5
        mult = np.log(abs(mov) + 1) * 2.2 / (0.001 * (diff if mov > 0 else -diff) + 2.2)
        delta = k * mult * (res - exp_h)
        rating[h] = eh + delta
        rating[a] = ea - delta
    return pd.DataFrame(rows, columns=["game_id", "elo_home", "elo_away"])
