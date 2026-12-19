"""Ensambla las entradas de simulación (jugadores, cuotas, eficiencia, disponibilidad) de los partidos de la semana."""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import teams as T
from . import players as PL
from . import props_model as PM
from . import injuries as INJ
from .simulate import TeamInput

MAX_PER_POS = {"QB": 3, "RB": 5, "WR": 7, "TE": 4}


def add_future_rows(pg: pd.DataFrame, upcoming: pd.DataFrame, roster: pd.DataFrame, season: int, week: int) -> pd.DataFrame:
    """Añade una fila 'futura' por jugador candidato (plantilla actual + aparecidos recientes) para calcular su estado hoy."""
    gidx = season * 30 + week
    last_by_pid = pg.sort_values("gidx").groupby("pid").tail(1).set_index("pid")
    rows = []
    teams_games = {}
    for r in upcoming.itertuples():
        teams_games[r.home_team] = (r.game_id, r.away_team, 1)
        teams_games[r.away_team] = (r.game_id, r.home_team, 0)
    cand: dict[str, str] = {}   # pid -> team
    recent_ids: set[str] = set()
    if len(roster):
        ro = roster[roster["position"].isin(["QB", "RB", "FB", "WR", "TE"]) & roster["team"].isin(teams_games)]
        for r in ro.itertuples():
            if isinstance(r.gsis_id, str):
                cand[r.gsis_id] = (r.team, r.status, r.position, r.full_name)
    # aparecidos en los últimos 4 partidos del equipo (por si la plantilla no está al día)
    for team in teams_games:
        tpg = pg[(pg["team"] == team)]
        recent = sorted(tpg["gidx"].unique())[-4:]
        for pid, nm, pos in tpg[tpg["gidx"].isin(recent)][["pid", "name", "pos"]].drop_duplicates("pid").itertuples(index=False):
            cand.setdefault(pid, (team, "ACT", pos, nm))
            recent_ids.add(pid)
    for pid, (team, status, pos, nm) in cand.items():
        if team not in teams_games:
            continue
        gid, opp, home = teams_games[team]
        rows.append({"pid": pid, "name": nm, "pos": "RB" if pos == "FB" else pos, "team": team, "opp": opp, "game_id": gid,
                     "season": season, "week": week, "gidx": gidx, "gameday": pd.NaT, "home": home,
                     "roster_status": status, "recent": pid in recent_ids, **{c: 0.0 for c in PL.RAW}})
    fut = pd.DataFrame(rows)
    return fut


def build_inputs(pg_hist: pd.DataFrame, fut: pd.DataFrame, pri: dict, ctx: pd.DataFrame, g: pd.DataFrame,
                 effects: dict, tv_models: dict, tv_hist: pd.DataFrame, report: pd.DataFrame, table: dict,
                 season: int, week: int, scenario: dict | None = None) -> dict:
    """Devuelve {game_id: {"home": TeamInput, "away": TeamInput, "meta": {...}}}."""
    both = pd.concat([pg_hist, fut], ignore_index=True).sort_values(["pid", "gidx"]).reset_index(drop=True)
    S = PL.decayed_state(both)
    F = PL.player_features(both, S, pri)
    both = pd.concat([both, F], axis=1)
    fut_f = both[both["game_id"].isin(fut["game_id"].unique()) & both["gameday"].isna()].copy()
    rep = report.set_index("gsis_id") if len(report) else pd.DataFrame()
    ctx_ix = ctx.set_index("game_id")
    g_ix = g.set_index("game_id")
    out: dict = {}
    for gid, gm in fut_f.groupby("game_id"):
        gc = ctx_ix.loc[gid]
        gg = g_ix.loc[gid]
        E = effects.get((season, week))
        teams_in = {}
        for team, tdf in gm.groupby("team"):
            home = 1 if team == gc["home_team"] else 0
            opp = gc["away_team"] if home else gc["home_team"]
            qb_sched = gc["home_qb_id"] if home else gc["away_qb_id"]
            sgn = 1 if home else -1
            margin_team = sgn * float(gg["fin_m"])
            total = float(gg["fin_t"])
            # --- volumen del equipo
            tvr = _team_vol_row(tv_hist, effects, E, team, opp, home, gc, margin_team, total, season, week, qb_sched)
            mu_att = float(tv_models["t_att"].predict(tvr)[0])
            mu_car = float(tv_models["t_car"].predict(tvr)[0])
            fp, fr = PM.defense_factors(E, opp)
            # --- jugadores
            rows = []
            for r in tdf.itertuples():
                rinfo = rep.loc[r.pid] if len(rep) and r.pid in rep.index else None
                if rinfo is not None and isinstance(rinfo, pd.DataFrame):
                    rinfo = rinfo.iloc[0]
                status = rinfo["report_status"] if rinfo is not None else None
                prac = rinfo["practice_status"] if rinfo is not None else None
                injury = (rinfo["report_primary_injury"] if rinfo is not None else None)
                pa, src = INJ.p_active(status, prac, r.pos, table)
                if rinfo is None:
                    if r.pos == "QB":     # la selección de QB es por prioridad: el suplente solo entra si el titular no está
                        pa, src = 0.985, "sin reporte de lesión"
                    else:
                        pa, src = INJ.p_unreported(r.pos, r.avg_tgt if pd.notna(r.avg_tgt) else 0.0,
                                                   r.avg_car if pd.notna(r.avg_car) else 0.0, table)
                rs = getattr(r, "roster_status", "ACT")
                if rs in ("RES", "INA", "PUP", "NFI", "SUS", "EXE", "CUT", "DEV") and (rinfo is None or status != "Questionable"):
                    pa, src = (0.0, f"plantilla: {rs}") if rs != "DEV" else (0.0, "práctica")
                rows.append({
                    "pid": r.pid, "name": r.name, "pos": r.pos, "p_active": float(pa), "avail_src": src,
                    "report_status": status if isinstance(status, str) else None,
                    "practice": prac if isinstance(prac, str) else None, "injury": injury if isinstance(injury, str) else None,
                    "tgt_share": float(r.tgt_share), "car_share": float(r.car_share), "catch": float(r.catch),
                    "ypr": float(r.ypr), "rectd_rate": float(r.rectd_rate), "ypc": float(r.ypc),
                    "rushtd_rate": float(r.rushtd_rate), "cmp_pct": float(r.cmp_pct), "ypc_qb": float(r.ypc_qb),
                    "ptd_rate": float(r.ptd_rate), "int_rate": float(r.int_rate), "sack_rate": float(r.sack_rate),
                    "g_eff": float(r.g_eff), "avg_att": float(r.avg_att) if pd.notna(r.avg_att) else 0.0,
                    "avg_tgt": float(r.avg_tgt) if pd.notna(r.avg_tgt) else 0.0,
                    "avg_car": float(r.avg_car) if pd.notna(r.avg_car) else 0.0,
                    "avg_rec": float(r.avg_rec) if pd.notna(r.avg_rec) else 0.0,
                    "avg_recyds": float(r.avg_recyds) if pd.notna(r.avg_recyds) else 0.0,
                    "avg_ryds": float(r.avg_ryds) if pd.notna(r.avg_ryds) else 0.0,
                    "avg_pyds": float(r.avg_pyds) if pd.notna(r.avg_pyds) else 0.0,
                    "is_sched_qb": bool(r.pos == "QB" and r.pid == qb_sched),
                    "recent": bool(getattr(r, "recent", False)),
                })
            pl = pd.DataFrame(rows)
            if scenario and scenario.get("team") == team:
                pl.loc[pl["pid"] == scenario["pid"], "p_active"] = scenario["p"]
            pl = _select_players(pl)
            # QB: prioridad = titular programado, luego por intentos recientes
            q = pl["pos"] == "QB"
            pl.loc[q, "qb_rank"] = (pl[q].assign(k=lambda d: -(d["is_sched_qb"].astype(float) * 1e6 + d["avg_att"]))
                                    .k.rank(method="first") - 1)
            # "otros": parte de la cuota que no está en los candidatos listados
            cand = pl[pl["p_active"] > 0]
            oth_t = max(0.03, 1 - float(cand["tgt_share"].sum()))
            oth_c = max(0.03, 1 - float(cand["car_share"].sum()))
            fgl = 1.7
            teams_in[("home" if home else "away")] = TeamInput(
                team=team, opp=opp, mu_att=mu_att, mu_car=mu_car, margin_exp=margin_team, f_pass=fp, f_rush=fr,
                fg_lambda=fgl, players=pl, oth_tgt=oth_t, oth_car=oth_c)
        if "home" in teams_in and "away" in teams_in:
            out[gid] = teams_in
    return out


def _select_players(pl: pd.DataFrame) -> pd.DataFrame:
    keep = []
    for pos, lim in MAX_PER_POS.items():
        d = pl[pl["pos"] == pos].copy()
        if pos == "QB":
            d["rel"] = d["is_sched_qb"].astype(float) * 1e6 + d["avg_att"] + d["g_eff"] * 0.1
        elif pos == "RB":
            d["rel"] = d["car_share"] + d["tgt_share"] * 1.2 + d["g_eff"] * 1e-3
        else:
            d["rel"] = d["tgt_share"] + d["g_eff"] * 1e-3
        keep.append(d.sort_values("rel", ascending=False).head(lim))
    out = pd.concat(keep, ignore_index=True)
    # solo candidatos con uso reciente (evita que suplentes con cuota "prior" inflen el denominador)
    out = out[out["recent"] | (out["g_eff"] >= 1.5) | (out["is_sched_qb"])]
    # descarta marginales sin rol
    role = (out["tgt_share"] + out["car_share"] > 0.012) | (out["pos"] == "QB")
    return out[role].reset_index(drop=True)


def _team_vol_row(tv_hist, effects, E, team, opp, home, gc, margin_team, total, season, week, qb_id) -> pd.DataFrame:
    hist = tv_hist[tv_hist["team"] == team].sort_values("gidx")
    tt_att = hist["t_att"].ewm(halflife=6, min_periods=2).mean().iloc[-1] if len(hist) else np.nan
    tt_car = hist["t_car"].ewm(halflife=6, min_periods=2).mean().iloc[-1] if len(hist) else np.nan
    row = {
        "margin_exp": margin_team, "implied": total / 2 + margin_team / 2, "total_line": gc["total_line"] if pd.notna(gc["total_line"]) else total,
        "home": home, "e_plays": PM.team_expect(E, team, opp, "plays"), "e_proe": PM.team_expect(E, team, opp, "proe"),
        "e_pass": PM.team_expect(E, team, opp, "pass", qb_id), "e_rush": PM.team_expect(E, team, opp, "rush"),
        "e_pts": PM.team_expect(E, team, opp, "pts"), "o_plays": PM.team_expect(E, opp, team, "plays"),
        "tt_att_avg": tt_att, "tt_car_avg": tt_car,
    }
    return pd.DataFrame([row])[PM.TEAM_VOL_FEATS]
