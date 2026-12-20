"""Backtest walk-forward de las proyecciones de jugadores (media y distribución completa).

Para cada semana histórica se reconstruye EXACTAMENTE lo que el sistema sabía antes del kickoff (ratings previos,
estado de jugadores, reporte de lesiones de esa semana, volumen del equipo entrenado solo con el pasado), se simula
el partido y se compara contra lo que ocurrió. Solo se evalúan jugadores que SÍ jugaron (distribución condicionada
a estar activo).

Limitación: no existen líneas históricas gratuitas de props, por lo que NO se puede medir ROI de props. Aquí se
mide algo más básico y necesario: ¿son las distribuciones del modelo precisas y calibradas?
"""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import players as PL, props_model as PM, injuries as INJ, week_inputs as WI, simulate as SIM
from . import data_download as dd, teams as T


STATS = {
    "rec_yds": ("recyds", ["WR", "TE", "RB"], "avg_recyds"),
    "rec": ("rec", ["WR", "TE", "RB"], "avg_rec"),
    "tgt": ("tgt", ["WR", "TE", "RB"], "avg_tgt"),
    "rush_yds": ("ryds", ["RB", "QB"], "avg_ryds"),
    "rush_att": ("car", ["RB", "QB"], "avg_car"),
    "pass_yds": ("pyds", ["QB"], "avg_pyds"),
    "pass_att": ("att", ["QB"], "avg_att"),
    "pass_td": ("ptd", ["QB"], None),
    "any_td": (None, ["WR", "TE", "RB", "QB"], None),
}
ROLE_MIN = {"rec_yds": ("avg_tgt", 3), "rec": ("avg_tgt", 3), "tgt": ("avg_tgt", 3), "rush_yds": ("avg_car", 6),
            "rush_att": ("avg_car", 6), "pass_yds": ("avg_att", 15), "pass_att": ("avg_att", 15),
            "pass_td": ("avg_att", 15), "any_td": ("avg_tgt", 2)}


def _sim_arr(sim_side: dict, pid: str, stat: str):
    if stat == "any_td":
        a = sim_side.get(f"{pid}|rec_td"); b = sim_side.get(f"{pid}|rush_td")
        if a is None or b is None:
            return None
        return ((a + b) > 0).astype(float)
    return sim_side.get(f"{pid}|{stat}")


def _over_at(arr, line: float, suffix: str) -> dict:
    a = np.rint(arr)
    return {f"p_over{suffix}": float((a > line).mean()), f"p_push{suffix}": float((a == line).mean())}


def run(ctx, g, effects, pg_hist_feat, pg_raw, pri, tv_hist, weeks: list[tuple[int, int]], n_sims: int = 3000,
        consts: dict | None = None, table: dict | None = None, seed: int = 11, verbose: bool = True,
        lines: dict | None = None, recal: dict | None = None) -> pd.DataFrame:
    """lines: {(game_id, pid, stat): línea} → añade P(más) del modelo en esa línea, sin y con la corrección `recal`."""
    from . import recalibrate as RC
    table = table or INJ.load_table()
    resid = None
    rows = []
    rng = np.random.default_rng(seed)
    ros_all = dd.load("rosters")
    actual = pg_raw.set_index(["pid", "game_id"])
    base = pg_hist_feat.set_index(["pid", "game_id"])
    for season, week in weeks:
        gidx = season * 30 + week
        up = ctx[(ctx["season"] == season) & (ctx["week"] == week) & ctx["played"]]
        if up.empty or (season, week) not in effects:
            continue
        pg_before = pg_raw[pg_raw["gidx"] < gidx]
        ro = ros_all[(ros_all["season"] == season) & (ros_all["week"] == week)].copy()
        if ro.empty:
            ro = ros_all[(ros_all["season"] == season)].copy()
        ro["team"] = ro["team"].map(T.norm)
        fut = WI.add_future_rows(pg_before, up, ro, season, week)
        rep = INJ.latest_report(season, week)
        tvb = tv_hist[tv_hist["gidx"] < gidx]
        tvm = {t: PM.fit_team_volume(tvb, t) for t in ("t_att", "t_car")}
        gsub = g[g["game_id"].isin(up["game_id"]) & g["fin_m"].notna() & g["fin_t"].notna()]
        if gsub.empty:
            continue
        inputs = WI.build_inputs(pg_before, fut, pri, ctx, gsub, effects, tvm, tvb, rep, table, season, week)
        # residuos para el marcador: solo del pasado (OOS de partidos anteriores)
        past = g[g["played"] & g["fin_m"].notna() & (g["gidx"] < gidx)]
        resid = np.column_stack([past["margin"] - past["fin_m"], past["game_total"] - past["fin_t"]]) if len(past) > 300 else None
        for gid, ti in inputs.items():
            gg = gsub[gsub["game_id"] == gid]
            if gg.empty:
                continue
            sim = SIM.simulate_game(rng, n_sims, ti["home"], ti["away"], float(gg["fin_m"].iloc[0]), float(gg["fin_t"].iloc[0]),
                                    resid, consts)
            for side in ("home", "away"):
                ssd = sim[side]
                T_ = ti[side]
                for pr in T_.players.itertuples():
                    key = (pr.pid, gid)
                    if key not in actual.index:
                        continue                                    # no jugó / sin estadísticas
                    act_row = actual.loc[key]
                    act_flag = ssd.get(f"{pr.pid}|active")
                    if act_flag is None or act_flag.sum() < 50:
                        continue
                    b = base.loc[key] if key in base.index else None
                    for stat, (acol, poss, bcol) in STATS.items():
                        if pr.pos not in poss:
                            continue
                        bn, thr = ROLE_MIN[stat]
                        if b is None or pd.isna(b.get(bn)) or b.get(bn) < thr or b.get("g_eff", 0) < 2:
                            continue
                        arr = _sim_arr(ssd, pr.pid, stat)
                        if arr is None:
                            continue
                        arr = arr[act_flag == 1]
                        if stat == "any_td":
                            y = float(act_row["rectd"] + act_row["rtd"] > 0)
                        else:
                            y = float(act_row[acol])
                        lt, eq = (arr < y).mean(), (arr == y).mean()
                        pit = lt + rng.random() * eq
                        mean, sd = float(arr.mean()), float(arr.std())
                        q = np.quantile(arr, [0.1, 0.25, 0.75, 0.9, 0.05, 0.95])
                        row = {"season": season, "week": week, "game_id": gid, "pid": pr.pid, "name": pr.name, "pos": pr.pos,
                               "stat": stat, "y": y, "mean": mean, "sd": sd, "pit": pit, "q10": q[0], "q25": q[1], "q75": q[2],
                               "q90": q[3], "q05": q[4], "q95": q[5], "p_active": pr.p_active,
                               "base_ewma": float(b.get(bcol)) if bcol and pd.notna(b.get(bcol)) else np.nan,
                               "g_eff": float(b.get("g_eff", 0)), "cv_hist": np.nan}
                        line = (lines or {}).get((gid, pr.pid, stat))
                        if line is not None:
                            row["line"] = float(line)
                            row.update(_over_at(arr, line, ""))
                            bn_, thr_ = ROLE_MIN[stat]
                            ginv = RC.pit_map(recal or {}, stat, mean)
                            fixed = RC.remap(arr.astype(float), ginv, np.random.default_rng(7)) if ginv is not None else arr
                            row.update(_over_at(fixed, line, "_cal"))
                        rows.append(row)
        if verbose:
            print(f"  {season} semana {week}: {len(rows)} filas acumuladas")
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame) -> dict:
    out = {}
    for stat, d in df.groupby("stat"):
        n = len(d)
        e = d["y"] - d["mean"]
        s = {"n": int(n), "mae": float(e.abs().mean()), "bias": float((d["mean"] - d["y"]).mean()),
             "rmse": float(np.sqrt((e ** 2).mean())), "mean_actual": float(d["y"].mean()),
             "cov50": float(((d["pit"] > 0.25) & (d["pit"] < 0.75)).mean()),
             "cov80": float(((d["pit"] > 0.10) & (d["pit"] < 0.90)).mean()),
             "cov90": float(((d["pit"] > 0.05) & (d["pit"] < 0.95)).mean()),
             "pit_hist": np.histogram(d["pit"], bins=10, range=(0, 1))[0].tolist()}
        b = d[d["base_ewma"].notna()]
        if len(b):
            s["mae_baseline_ewma"] = float((b["y"] - b["base_ewma"]).abs().mean())
            s["mae_model_same_rows"] = float((b["y"] - b["mean"]).abs().mean())
        if stat in ("any_td", "pass_td"):
            p = d["mean"].clip(0.001, 0.999) if stat == "any_td" else None
            if p is not None:
                s["brier"] = float(((p - d["y"]) ** 2).mean())
                s["brier_base_rate"] = float(((d["y"].mean() - d["y"]) ** 2).mean())
        out[stat] = s
    return out
