"""Proyección de jugadores = VOLUMEN del equipo × CUOTA del jugador × EFICIENCIA (ajustada por rival).

1. Volumen del equipo (intentos de pase y acarreos): ridge walk-forward con game script (spread/total de mercado),
   ritmo y PROE del equipo.
2. Cuotas de jugador (targets, acarreos): encogidas hacia el prior de su posición y RENORMALIZADAS entre quienes
   están disponibles (si el WR1 no juega, sus targets se reparten proporcionalmente entre los demás).
3. Eficiencia: catch rate, yardas por recepción/acarreo, TD por oportunidad (shrinkage) × factor de la defensa rival.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TEAM_VOL_FEATS = ["margin_exp", "implied", "total_line", "home", "e_plays", "e_proe", "e_pass", "e_rush", "e_pts",
                  "o_plays", "tt_att_avg", "tt_car_avg"]


def team_expect(E: dict, team: str, opp: str, m: str, qb: str | None = None) -> float:
    e = E.get(m)
    if e is None:
        return np.nan
    v = e.mu + e.off.get(team, 0.0) - e.deff.get(opp, 0.0)
    if qb is not None and qb in e.qb:
        v += e.qb[qb]
    return v


def build_team_volume_table(pg: pd.DataFrame, ctx: pd.DataFrame, effects: dict) -> pd.DataFrame:
    """Una fila por (partido, equipo): volumen real (si se jugó) y variables pre-partido."""
    tg = pg.drop_duplicates(["game_id", "team"])[["game_id", "team", "opp", "season", "week", "gidx", "home",
                                                   "t_att", "t_car", "t_tgt", "t_pyds", "t_ryds", "t_ptd", "t_rtd"]]
    c = ctx.set_index("game_id")
    rows = []
    for r in tg.itertuples():
        if r.game_id not in c.index:
            continue
        gm = c.loc[r.game_id]
        E = effects.get((int(r.season), int(r.week)))
        if E is None:
            continue
        spread = gm["spread_line"]
        tot = gm["total_line"]
        sgn = 1 if r.home == 1 else -1
        margin = sgn * spread if pd.notna(spread) else np.nan
        qb = gm["home_qb_id"] if r.home == 1 else gm["away_qb_id"]
        rows.append({
            "game_id": r.game_id, "team": r.team, "margin_exp": margin, "total_line": tot,
            "implied": (tot / 2 + margin / 2) if pd.notna(tot) and pd.notna(margin) else np.nan,
            "e_plays": team_expect(E, r.team, r.opp, "plays"), "o_plays": team_expect(E, r.opp, r.team, "plays"),
            "e_proe": team_expect(E, r.team, r.opp, "proe"), "e_pass": team_expect(E, r.team, r.opp, "pass", qb),
            "e_rush": team_expect(E, r.team, r.opp, "rush"), "e_pts": team_expect(E, r.team, r.opp, "pts"),
            "f_pass": defense_factors(E, r.opp)[0], "f_rush": defense_factors(E, r.opp)[1],
        })
    X = pd.DataFrame(rows)
    out = tg.merge(X, on=["game_id", "team"], how="inner")
    # promedios históricos del propio equipo (decaídos, previos): intentos/acarreos recientes
    out = out.sort_values(["team", "gidx"])
    for src, dst in (("t_att", "tt_att_avg"), ("t_car", "tt_car_avg")):
        out[dst] = out.groupby("team")[src].transform(lambda s: s.shift().ewm(halflife=6, min_periods=2).mean())
    return out.reset_index(drop=True)


def _ridge(alpha=30.0):
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=alpha))


def team_volume_walk_forward(tv: pd.DataFrame, target: str, start_season: int = 2020, alpha: float = 30.0) -> pd.Series:
    pred = pd.Series(np.nan, index=tv.index)
    ok = tv[target].notna()
    for (s, w), idx in tv.groupby(["season", "week"]).groups.items():
        if s < start_season:
            continue
        gidx = s * 30 + w
        tr = tv[ok & (tv["gidx"] < gidx)]
        if len(tr) < 500:
            continue
        m = _ridge(alpha).fit(tr[TEAM_VOL_FEATS], tr[target])
        pred.loc[idx] = m.predict(tv.loc[idx, TEAM_VOL_FEATS])
    return pred


def fit_team_volume(tv: pd.DataFrame, target: str, alpha: float = 30.0):
    tr = tv[tv[target].notna()]
    return _ridge(alpha).fit(tr[TEAM_VOL_FEATS], tr[target])


# ----------------------------------------------------------------------------- compartir cuotas entre disponibles
def renormalize_shares(df: pd.DataFrame, share_col: str, active_col: str, cand_col: str = "cand", floor_oth: float = 0.03) -> pd.Series:
    """share' = share / (sum(share de activos) + otros), otros = max(floor, 1 - sum(share de candidatos))."""
    g = df.groupby(["game_id", "team"])
    sum_act = (df[share_col] * df[active_col]).groupby([df["game_id"], df["team"]]).transform("sum")
    sum_cand = (df[share_col] * df[cand_col]).groupby([df["game_id"], df["team"]]).transform("sum")
    oth = (1 - sum_cand).clip(lower=floor_oth)
    return df[share_col] / (sum_act + oth)


def defense_factors(effects_E: dict, opp: str) -> tuple[float, float]:
    """Factores multiplicativos de eficiencia por la defensa rival (1 = promedio de liga)."""
    ep, er = effects_E.get("ypdb"), effects_E.get("ypc")
    fp = 1.0 - (ep.deff.get(opp, 0.0) / ep.mu) if ep and ep.mu else 1.0
    fr = 1.0 - (er.deff.get(opp, 0.0) / er.mu) if er and er.mu else 1.0
    return float(np.clip(fp, 0.8, 1.2)), float(np.clip(fr, 0.8, 1.2))


# ----------------------------------------------------------------------------- proyección de medias (evaluación)
def candidate_table(pg: pd.DataFrame, lookback: int = 4) -> pd.DataFrame:
    """Para cada (partido, equipo): activos (con fila ese partido) y candidatos (aparecieron en los últimos
    `lookback` partidos del equipo). Los candidatos inactivos usan sus últimas características conocidas."""
    tgp = pg[["game_id", "team", "gidx", "pid"]].drop_duplicates()
    games = tgp.drop_duplicates(["game_id", "team"])[["game_id", "team", "gidx"]].sort_values(["team", "gidx"])
    by_game = tgp.groupby(["game_id", "team"])["pid"].apply(set).to_dict()
    rows = []
    for team, gdf in games.groupby("team"):
        ids = gdf["game_id"].tolist()
        gix = gdf["gidx"].tolist()
        for k, gid in enumerate(ids):
            act = by_game[(gid, team)]
            prev = set()
            for j in range(max(0, k - lookback), k):
                prev |= by_game[(ids[j], team)]
            for pid in act | prev:
                rows.append((gid, team, gix[k], pid, 1 if pid in act else 0))
    return pd.DataFrame(rows, columns=["game_id", "team", "gidx", "pid", "active"])


FEAT_COLS = ["pos", "tgt_share", "car_share", "catch", "ypr", "rectd_rate", "ypc", "rushtd_rate", "cmp_pct", "ypc_qb",
             "ptd_rate", "int_rate", "sack_rate", "g_eff", "avg_att", "avg_car", "avg_tgt", "avg_rec", "avg_recyds",
             "avg_ryds", "avg_pyds"]


def attach_features_to_candidates(cand: pd.DataFrame, pg: pd.DataFrame) -> pd.DataFrame:
    """Características por candidato: las de su fila (si jugó) o las más recientes anteriores (merge_asof)."""
    base = pg[["pid", "game_id", "gidx", "name"] + FEAT_COLS].copy()
    act = cand[cand["active"] == 1].merge(base.drop(columns=["gidx"]), on=["pid", "game_id"], how="left")
    ina = cand[cand["active"] == 0].copy()
    ina["gidx"] = ina["gidx"].astype("int64")
    ina = ina.sort_values("gidx")
    last = base.assign(gidx=base["gidx"].astype("int64")).sort_values("gidx").rename(columns={"gidx": "gidx_last", "game_id": "game_last"})
    ina = pd.merge_asof(ina, last.drop(columns=[]), left_on="gidx", right_on="gidx_last", by="pid",
                        direction="backward", allow_exact_matches=False)
    ina = ina.drop(columns=["gidx_last", "game_last"])
    return pd.concat([act, ina], ignore_index=True)
