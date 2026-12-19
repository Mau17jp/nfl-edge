"""Tabla jugador-partido y características PRE-partido (sin fuga de información).

Para cada jugador y partido se calcula el estado "decaído" de sus partidos anteriores:
    S_t = lam_game * S_(t-1) + x_(t-1)         (lam_offseason al cambiar de temporada)
y con él, tasas encogidas (shrinkage bayesiano empírico) hacia un prior por posición:
    tasa = (S_num + k * prior) / (S_den + k)
Separa VOLUMEN (cuota de targets, acarreos, intentos) de EFICIENCIA (catch rate, yardas por recepción,
yardas por acarreo, TD por oportunidad).
"""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import teams as T

POS_OK = {"QB", "RB", "FB", "WR", "TE"}
RAW = ["games", "att", "cmp", "pyds", "ptd", "int", "sack", "car", "ryds", "rtd", "tgt", "rec", "recyds", "rectd", "airyds",
       "t_att", "t_car", "t_tgt", "t_ptd", "t_rtd", "t_rectd", "t_pyds", "t_ryds"]

# Priors fijos (calculados con 2018-2019 → nunca "ven" el periodo de prueba) y pseudo-conteos de encogimiento
K = {"tgt_share": 20.0, "catch": 35.0, "ypr": 30.0, "rectd": 140.0, "car_share": 15.0, "ypc": 50.0, "rushtd": 220.0,
     "cmp": 120.0, "ypc_qb": 100.0, "ptd": 220.0, "int": 280.0, "sack": 200.0, "airy": 40.0}


def build_player_games(ps: pd.DataFrame, ctx: pd.DataFrame) -> pd.DataFrame:
    p = ps[ps["season_type"].isin(["REG", "POST"]) & ps["position"].isin(POS_OK)].copy()
    p["team"] = p["team"].map(T.norm)
    p["opp"] = p["opponent_team"].map(T.norm)
    p["pos"] = p["position"].replace({"FB": "RB"})
    ren = {"player_id": "pid", "player_display_name": "name", "attempts": "att", "completions": "cmp",
           "passing_yards": "pyds", "passing_tds": "ptd", "passing_interceptions": "int", "sacks_suffered": "sack",
           "carries": "car", "rushing_yards": "ryds", "rushing_tds": "rtd", "targets": "tgt", "receptions": "rec",
           "receiving_yards": "recyds", "receiving_tds": "rectd", "receiving_air_yards": "airyds"}
    p = p.drop(columns=["game_id"], errors="ignore").rename(columns=ren)
    for c in ["att", "cmp", "pyds", "ptd", "int", "sack", "car", "ryds", "rtd", "tgt", "rec", "recyds", "rectd", "airyds"]:
        p[c] = p[c].fillna(0.0).astype(float)
    # game_id desde el calendario
    m = pd.concat([
        ctx[["game_id", "season", "week", "home_team", "gidx", "gameday"]].rename(columns={"home_team": "team"}).assign(home=1),
        ctx[["game_id", "season", "week", "away_team", "gidx", "gameday"]].rename(columns={"away_team": "team"}).assign(home=0),
    ])
    p = p.merge(m, on=["season", "week", "team"], how="inner")
    # contexto del equipo en ese partido
    g = p.groupby(["game_id", "team"])
    tc = pd.DataFrame({
        "t_att": g["att"].sum(), "t_car": g["car"].sum(), "t_tgt": g["tgt"].sum(), "t_ptd": g["ptd"].sum(),
        "t_rtd": g["rtd"].sum(), "t_rectd": g["rectd"].sum(), "t_pyds": g["pyds"].sum(), "t_ryds": g["ryds"].sum(),
    }).reset_index()
    p = p.merge(tc, on=["game_id", "team"], how="left")
    p["games"] = 1.0
    p = _add_zero_stat_rows(p, tc, m)
    keep = ["pid", "name", "pos", "team", "opp", "game_id", "season", "week", "gidx", "gameday", "home"] + [c for c in RAW if c in p.columns]
    return p[keep].sort_values(["pid", "gidx"]).reset_index(drop=True)


def _add_zero_stat_rows(p: pd.DataFrame, tc: pd.DataFrame, gm: pd.DataFrame) -> pd.DataFrame:
    """player_stats solo tiene filas de quien registró alguna estadística. Un jugador que estuvo en cancha y NO recibió
    ni un target ni un acarreo no aparece → sus cuotas quedaban sesgadas al alza. Se añaden filas en cero a partir de
    los snaps reales (nflverse snap_counts, offense_snaps > 0)."""
    from . import data_download as dd
    snaps, ros = dd.load("snap_counts"), dd.load("rosters")
    if snaps.empty or ros.empty:
        return p
    m = ros[["gsis_id", "pfr_id"]].dropna().drop_duplicates("pfr_id")
    s = snaps[snaps["position"].isin(["QB", "RB", "FB", "WR", "TE"]) & (snaps["offense_snaps"].fillna(0) > 0)].copy()
    s["team"] = s["team"].map(T.norm)
    s["opp"] = s["opponent"].map(T.norm)
    s = s.merge(m, left_on="pfr_player_id", right_on="pfr_id", how="inner")
    s["pid"] = s["gsis_id"]
    s = s[["pid", "player", "position", "team", "opp", "season", "week"]].drop_duplicates(["pid", "season", "week"])
    have = p[["pid", "season", "week"]].drop_duplicates()
    z = s.merge(have.assign(_h=1), on=["pid", "season", "week"], how="left")
    z = z[z["_h"].isna()].drop(columns="_h")
    if z.empty:
        return p
    z = z.rename(columns={"player": "name"})
    z["pos"] = z["position"].replace({"FB": "RB"})
    z = z.drop(columns="position").merge(gm, on=["season", "week", "team"], how="inner")
    z = z.merge(tc, on=["game_id", "team"], how="left")
    for c in ["att", "cmp", "pyds", "ptd", "int", "sack", "car", "ryds", "rtd", "tgt", "rec", "recyds", "rectd", "airyds"]:
        z[c] = 0.0
    z["games"] = 1.0
    z = z[z["t_att"].notna()]
    return pd.concat([p, z[[c for c in p.columns if c in z.columns]]], ignore_index=True)


def decayed_state(pg: pd.DataFrame, lam_game: float = 0.92, lam_off: float = 0.80) -> pd.DataFrame:
    """Suma decaída (S_*) de los partidos ANTERIORES de cada jugador, alineada a pg."""
    vals = pg[RAW].to_numpy(float)
    pid = pg["pid"].to_numpy()
    season = pg["season"].to_numpy()
    out = np.zeros_like(vals)
    S = np.zeros(vals.shape[1])
    prev_p, prev_s = None, None
    for i in range(len(pg)):
        if pid[i] != prev_p:
            S = np.zeros(vals.shape[1]); prev_p = pid[i]; prev_s = season[i]
        elif season[i] != prev_s:
            S = S * lam_off; prev_s = season[i]
        out[i] = S
        S = S * lam_game + vals[i]
    return pd.DataFrame(out, columns=[f"S_{c}" for c in RAW], index=pg.index)


def compute_priors(pg: pd.DataFrame, seasons=(2018, 2019)) -> dict:
    d = pg[pg["season"].isin(seasons)]
    pri: dict = {}
    for pos, grp in d.groupby("pos"):
        tg_, rc_ = grp["tgt"].sum(), grp["rec"].sum()
        car_ = grp["car"].sum()
        pri[pos] = {
            "catch": rc_ / tg_ if tg_ > 50 else 0.65,
            "ypr": grp["recyds"].sum() / rc_ if rc_ > 20 else 10.5,
            "rectd": grp["rectd"].sum() / tg_ if tg_ > 50 else 0.04,
            "ypc": grp["ryds"].sum() / car_ if car_ > 50 else 4.2,
            "rushtd": grp["rtd"].sum() / car_ if car_ > 50 else 0.04,
        }
    # cuotas medias (de jugadores con >=40% de los partidos del equipo) como prior de cuota
    qb = d[d["pos"] == "QB"]
    pri["QB"].update({
        "cmp": qb["cmp"].sum() / qb["att"].sum(), "ypc_qb": qb["pyds"].sum() / max(qb["cmp"].sum(), 1),
        "ptd": qb["ptd"].sum() / qb["att"].sum(), "int": qb["int"].sum() / qb["att"].sum(),
        "sack": qb["sack"].sum() / (qb["att"].sum() + qb["sack"].sum()),
        "car_share": 0.06,
    })
    pri["share_tgt"] = {"WR": 0.16, "TE": 0.11, "RB": 0.07, "QB": 0.0}
    pri["share_car"] = {"WR": 0.01, "TE": 0.0, "RB": 0.22, "QB": 0.06}
    pri["lg"] = {"ypdb": 6.0, "ypc": 4.3}
    return pri


def shrink(num, den, prior, k):
    return (num + k * prior) / (den + k)


def player_features(pg: pd.DataFrame, S: pd.DataFrame, pri: dict, K: dict | None = None) -> pd.DataFrame:
    """Tasas y cuotas PRE-partido (una fila por jugador-partido, alineada a pg)."""
    K = {**globals()["K"], **(K or {})}
    f = pd.DataFrame(index=pg.index)
    pos = pg["pos"]
    pr = lambda key: pos.map(lambda x: pri.get(x, {}).get(key, np.nan)).astype(float)
    f["g_eff"] = S["S_games"]
    # volumen
    # jugadores sin historial reciente: el prior de cuota se reduce (rol desconocido ≈ suplente)
    conf = np.clip(S["S_games"] / 3.0, 0.25, 1.0)
    sh_t = pos.map(pri["share_tgt"]).astype(float) * conf
    sh_c = pos.map(pri["share_car"]).astype(float) * conf
    f["tgt_share"] = shrink(S["S_tgt"], S["S_t_tgt"], sh_t, K["tgt_share"])
    f["car_share"] = shrink(S["S_car"], S["S_t_car"], sh_c, K["car_share"])
    # eficiencia receptor/corredor
    f["catch"] = shrink(S["S_rec"], S["S_tgt"], pr("catch"), K["catch"])
    f["ypr"] = shrink(S["S_recyds"], S["S_rec"], pr("ypr"), K["ypr"])
    f["rectd_rate"] = shrink(S["S_rectd"], S["S_tgt"], pr("rectd"), K["rectd"])
    f["ypc"] = shrink(S["S_ryds"], S["S_car"], pr("ypc"), K["ypc"])
    f["rushtd_rate"] = shrink(S["S_rtd"], S["S_car"], pr("rushtd"), K["rushtd"])
    # QB
    q = pri["QB"]
    f["cmp_pct"] = shrink(S["S_cmp"], S["S_att"], q["cmp"], K["cmp"])
    f["ypc_qb"] = shrink(S["S_pyds"], S["S_cmp"], q["ypc_qb"], K["ypc_qb"])
    f["ptd_rate"] = shrink(S["S_ptd"], S["S_att"], q["ptd"], K["ptd"])
    f["int_rate"] = shrink(S["S_int"], S["S_att"], q["int"], K["int"])
    f["sack_rate"] = shrink(S["S_sack"], S["S_att"] + S["S_sack"], q["sack"], K["sack"])
    # promedios decaídos por partido (para línea base y rol de QB)
    gg = S["S_games"].replace(0, np.nan)
    for c in ("att", "car", "tgt", "rec", "recyds", "ryds", "pyds"):
        f[f"avg_{c}"] = S[f"S_{c}"] / gg
    f["avg_t_att"] = S["S_t_att"] / gg
    f["avg_t_car"] = S["S_t_car"] / gg
    return f
