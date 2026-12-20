"""Construcción de los archivos JSON/binarios que lee la app web (todo estático: sin servidor)."""
from __future__ import annotations
import copy
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as CFG
from . import teams as T
from . import odds_math as OM
from . import picks as PK
from . import risk as RK
from . import simulate as SIM
from . import props_model as PM
from . import game_predict as GP
from . import odds_fetch as OF
from . import recalibrate as RC

STATS_BY_POS = {
    "QB": ["pass_yds", "pass_att", "cmp", "pass_td", "int", "rush_yds", "rush_att", "any_td"],
    "RB": ["rush_yds", "rush_att", "rec", "rec_yds", "tgt", "any_td"],
    "WR": ["rec", "rec_yds", "tgt", "any_td"],
    "TE": ["rec", "rec_yds", "tgt", "any_td"],
}
BASE_COL = {"rec_yds": "avg_recyds", "rec": "avg_rec", "tgt": "avg_tgt", "rush_yds": "avg_ryds", "rush_att": "avg_car",
            "pass_yds": "avg_pyds", "pass_att": "avg_att"}
SIM_STATS = {"QB": ["pass_yds", "pass_td"], "RB": ["rush_yds", "rec_yds", "rec", "any_td"], "WR": ["rec_yds", "rec", "any_td"],
             "TE": ["rec_yds", "rec", "any_td"]}
LOG_COLS = {"pass_yds": "pyds", "pass_att": "att", "cmp": "cmp", "pass_td": "ptd", "int": "int", "rush_yds": "ryds",
            "rush_att": "car", "rec": "rec", "rec_yds": "recyds", "tgt": "tgt"}


# ----------------------------------------------------------------------------- JSON
def clean(o):
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return clean(o.tolist())
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if (math.isnan(f) or math.isinf(f)) else (round(f, 5) if abs(f) < 1e6 else f)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, datetime)):
        return None if pd.isna(o) else o.isoformat()
    if o is pd.NaT:
        return None
    return o


def write_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean(obj), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ----------------------------------------------------------------------------- tendencias y matchups
def team_trends(ctx: pd.DataFrame, team: str, before_gidx: int, n: int = 6) -> dict:
    d = ctx[ctx["played"] & (ctx["gidx"] < before_gidx) & ((ctx["home_team"] == team) | (ctx["away_team"] == team))].sort_values("gidx").tail(n)
    rows = []
    ats_w = ats_l = ou_o = ou_u = 0
    for r in d.itertuples():
        home = r.home_team == team
        pts, opp_pts = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        margin = pts - opp_pts
        sl = r.spread_line if pd.notna(r.spread_line) else np.nan
        ats = None
        if pd.notna(sl):
            line_team = -sl if home else sl            # hándicap del equipo
            v = margin + line_team
            ats = "G" if v > 0 else "P" if v < 0 else "E"
            ats_w += v > 0; ats_l += v < 0
        ou = None
        if pd.notna(r.total_line):
            t = pts + opp_pts
            ou = "O" if t > r.total_line else "U" if t < r.total_line else "E"
            ou_o += t > r.total_line; ou_u += t < r.total_line
        rows.append({"week": int(r.week), "season": int(r.season), "opp": r.away_team if home else r.home_team, "home": bool(home),
                     "pts": int(pts), "opp_pts": int(opp_pts), "ats": ats, "ou": ou, "line": None if pd.isna(sl) else float(-sl if home else sl),
                     "total": None if pd.isna(r.total_line) else float(r.total_line)})
    return {"games": rows, "ats": [int(ats_w), int(ats_l)], "ou": [int(ou_o), int(ou_u)]}


def matchup_table(E: dict, home: str, away: str, qb_h: str | None, qb_a: str | None) -> list[dict]:
    if not E:
        return []
    names = {"pass": "EPA por pase (con QB)", "rush": "EPA por carrera", "sr": "Success rate", "pts": "Puntos esperados",
             "plays": "Jugadas (ritmo)", "proe": "Pase sobre lo esperado", "sack": "Tasa de sacks (equipo)"}
    out = []
    for m, lab in names.items():
        e = E.get(m)
        if e is None:
            continue
        offs = sorted(e.off.items(), key=lambda kv: -kv[1])
        defs = sorted(e.deff.items(), key=lambda kv: -kv[1])
        rk_o = {t: i + 1 for i, (t, _) in enumerate(offs)}
        rk_d = {t: i + 1 for i, (t, _) in enumerate(defs)}
        if m == "sack":     # menos sacks recibidos es mejor para el ataque; para la defensa, más sacks es mejor
            rk_o = {t: i + 1 for i, (t, _) in enumerate(sorted(e.off.items(), key=lambda kv: kv[1]))}
        out.append({"metric": m, "label": lab,
                    "home_off": e.off.get(home), "home_off_rank": rk_o.get(home), "away_def": e.deff.get(away), "away_def_rank": rk_d.get(away),
                    "away_off": e.off.get(away), "away_off_rank": rk_o.get(away), "home_def": e.deff.get(home), "home_def_rank": rk_d.get(home),
                    "home_exp": PM.team_expect(E, home, away, m, qb_h if m == "pass" else None),
                    "away_exp": PM.team_expect(E, away, home, m, qb_a if m == "pass" else None), "n_teams": len(offs)})
    return out


def defense_vs_position(pg: pd.DataFrame, season: int, gidx_now: int, last_n: int = 8) -> dict:
    """Yardas permitidas por partido de cada defensa a QB / RB / WR / TE (temporada actual, últimos N partidos del rival)."""
    d = pg[(pg["season"] == season) & (pg["gidx"] < gidx_now)]
    if d.empty:
        return {}
    rows = []
    for pos, col in (("QB", "pyds"), ("RB", "ryds"), ("WR", "recyds"), ("TE", "recyds"), ("RB_rec", "recyds")):
        dd = d[d["pos"] == pos.split("_")[0]]
        per_game = dd.groupby(["opp", "game_id", "gidx"])[col].sum().reset_index().sort_values("gidx")
        per_game = per_game.groupby("opp").tail(last_n)
        v = per_game.groupby("opp")[col].mean()
        league = v.mean()
        rank = v.rank(ascending=False, method="min")        # 1 = permite más (peor defensa)
        for t in v.index:
            rows.append((t, pos, float(v[t]), float(league), int(rank[t]), len(v)))
    out: dict = {}
    for t, pos, v, lg, rk, n in rows:
        out.setdefault(t, {})[pos] = {"allowed": v, "league": lg, "rank": rk, "n": n}
    return out


# ----------------------------------------------------------------------------- argumentos en español
def build_arguments(r: pd.Series, gg: pd.Series, expl_m: list[dict], expl_t: list[dict], inj_key: list[dict], flags: dict) -> list[dict]:
    """Lista de argumentos con hechos medibles. Cada uno trae `tipo`: pro / contra / contexto."""
    args = []
    home, away = r["home_team"], r["away_team"]
    mu_m, mkt_m = float(gg["fin_m"]), float(gg["mkt_m"]) if pd.notna(gg.get("mkt_m")) else np.nan
    pure_m = float(gg["pure_m"])
    if pd.notna(mkt_m):
        diff = pure_m - mkt_m
        args.append({"tipo": "contexto", "titulo": "Modelo independiente vs. mercado",
                     "texto": f"Sin mirar la línea, el modelo estadístico proyecta {home} {pure_m:+.1f} frente a {away}; el mercado dice {mkt_m:+.1f}. "
                              f"Diferencia: {diff:+.1f} puntos. En el backtest (2022+) esa diferencia NO ha demostrado ser una ventaja: la línea de cierre fue igual o mejor que el modelo."})
    top = sorted(expl_m, key=lambda x: -abs(x["pts"]))[:3]
    if top:
        s = "; ".join(f"{t['label']}: {t['pts']:+.1f} pts" for t in top)
        args.append({"tipo": "contexto", "titulo": "Qué mueve el margen del modelo", "texto": f"Mayores contribuciones al margen (a favor de {home} si es positivo): {s}."})
    if pd.notna(r.get("wx_wind")) and not r.get("roof_closed", 0) > 0.5:
        w, tmp, pr = r["wx_wind"], r.get("wx_temp"), r.get("wx_precip")
        bits = []
        if w >= 15: bits.append(f"viento de {w:.0f} mph (pronóstico a la hora del kickoff)")
        if pd.notna(tmp) and tmp <= 32: bits.append(f"temperatura de {tmp:.0f} °F")
        if pd.notna(pr) and pr >= 0.05: bits.append(f"precipitación de {pr:.2f} in/h")
        if bits:
            args.append({"tipo": "contra", "titulo": "Clima relevante", "texto": "; ".join(bits)[0].upper() + "; ".join(bits)[1:] + ". Historia: en nuestros datos el clima casi no mejora la predicción de totales; úsalo como contexto, no como señal."})
    for ik in inj_key[:4]:
        args.append({"tipo": "contra", "titulo": f"Incertidumbre: {ik['name']} ({ik['team']})",
                     "texto": f"{ik['name']} ({ik['pos']}) figura como {ik['status'] or 'sin designación'}; probabilidad estimada de jugar {ik['p_active']*100:.0f} % ({ik['src']}). Las proyecciones ya promedian ambos escenarios."})
    if not flags.get("report"):
        args.append({"tipo": "contra", "titulo": "Sin reporte de lesiones", "texto": "No hay reporte oficial de lesiones cargado para esta semana; se usan probabilidades de disponibilidad genéricas."})
    if r.get("div_game"):
        args.append({"tipo": "contexto", "titulo": "Partido divisional", "texto": "Los partidos divisionales suelen ser más cerrados; el modelo incluye la variable pero su efecto medido es pequeño."})
    if r.get("short_week_home") or r.get("short_week_away"):
        who = home if r.get("short_week_home") else away
        args.append({"tipo": "contexto", "titulo": "Semana corta", "texto": f"{who} juega con menos de 7 días de descanso."})
    return args


# ----------------------------------------------------------------------------- jugadores
def _team_qb_p(players: pd.DataFrame) -> float | None:
    q = players[(players["pos"] == "QB") & (players["is_sched_qb"])]
    return float(q["p_active"].iloc[0]) if len(q) else None


def player_logs(pg: pd.DataFrame, pid: str, n: int = 10) -> list[dict]:
    d = pg[pg["pid"] == pid].sort_values("gidx").tail(n)
    rows = []
    for r in d.itertuples():
        rows.append({"season": int(r.season), "week": int(r.week), "opp": r.opp, "home": bool(r.home),
                     **{k: float(getattr(r, c)) for k, c in LOG_COLS.items()}, "any_td": float((r.rectd + r.rtd) > 0)})
    return rows


def build_players(side: str, T_: SIM.TeamInput, sim_side: dict, margin_team: np.ndarray, pg: pd.DataFrame, perf: dict,
                  flags: dict, data_age_h: float) -> list[dict]:
    pl = T_.players
    qb_p = _team_qb_p(pl)
    out = []
    for r in pl.itertuples():
        act = sim_side.get(f"{r.pid}|active")
        if act is None:
            continue
        act = act.astype(bool)
        n_act = int(act.sum())
        item = {"pid": r.pid, "name": r.name, "pos": r.pos, "team": T_.team, "p_active": r.p_active, "avail_src": r.avail_src,
                "status": r.report_status, "practice": r.practice, "injury": r.injury, "tgt_share": r.tgt_share, "car_share": r.car_share,
                "g_eff": r.g_eff, "backup": bool(r.pos == "QB" and not r.is_sched_qb and r.qb_rank > 0), "sim_p_active": float(act.mean()), "dists": {}, "conf": {}, "base": {}, "corr": {},
                "log": player_logs(pg, r.pid)}
        if n_act >= 200:
            for stat in STATS_BY_POS.get(r.pos, []):
                if stat == "any_td":
                    a, b = sim_side.get(f"{r.pid}|rec_td"), sim_side.get(f"{r.pid}|rush_td")
                    if a is None or b is None:
                        continue
                    arr = ((a + b) > 0).astype(float)
                else:
                    arr = sim_side.get(f"{r.pid}|{stat}")
                    if arr is None:
                        continue
                x = arr[act].astype(float)
                if stat in ("rush_yds", "rush_att") and r.pos == "QB" and x.mean() < 0.5:
                    continue
                if stat in ("rec", "rec_yds", "tgt", "any_td", "rush_yds", "rush_att") and r.pos != "QB" and x.mean() < 0.05 and stat != "any_td":
                    continue
                d = PK.make_dist(x, stat)
                item["dists"][stat] = d
                mu = float(x.mean())
                base = getattr(r, BASE_COL[stat], None) if stat in BASE_COL and hasattr(r, BASE_COL[stat]) else None
                if base is None and stat in BASE_COL:
                    base = None
                item["base"][stat] = base
                corr = float(np.corrcoef(x, margin_team[act])[0, 1]) if x.std() > 0 else 0.0
                item["corr"][stat] = corr
                cv = float(x.std() / mu) if mu > 0.05 else 2.0
                comp = RK.components_prop(g_eff=float(r.g_eff), cv=cv, model_mean=mu, base_mean=base if stat in BASE_COL else None,
                                          p_active=float(r.p_active), qb_p_active=qb_p, corr_margin=corr,
                                          backtest_skill=RK.backtest_skill_from_summary(perf.get(stat)), data_flags=flags, data_age_h=data_age_h)
                c = RK.confidence(comp, "prop")
                item["conf"][stat] = {"score": c["score"], "nivel": c["nivel"], "c": {k: (None if v is None else round(float(v), 3)) for k, v in comp.items()},
                                      "faltantes": c["faltantes"]}
        out.append(item)
    return out


def sim_matrix(sim: dict, players_h: list[dict], players_a: list[dict], n_store: int) -> tuple[list[str], np.ndarray, list[dict]]:
    """Columnas de simulaciones conjuntas para parlays: puntos de ambos equipos + jugadores top."""
    cols: dict[str, np.ndarray] = {"home_pts": sim["home_pts"][:n_store], "away_pts": sim["away_pts"][:n_store]}
    meta = []
    for side_key, plist in (("home", players_h), ("away", players_a)):
        s = sim[side_key]
        cand = [p for p in plist if p["p_active"] >= 0.3 and p["dists"]]
        qbs = sorted([p for p in cand if p["pos"] == "QB"], key=lambda p: -p["p_active"])[:1]
        sk = sorted([p for p in cand if p["pos"] != "QB"], key=lambda p: -(p["tgt_share"] + p["car_share"]))[:5]
        for p in qbs + sk:
            pid = p["pid"]
            cols[f"{pid}|act"] = s[f"{pid}|active"][:n_store]
            for stat in SIM_STATS[p["pos"]]:
                if stat == "any_td":
                    a, b = s.get(f"{pid}|rec_td"), s.get(f"{pid}|rush_td")
                    if a is None or b is None:
                        continue
                    arr = ((a + b) > 0).astype(float)
                else:
                    arr = s.get(f"{pid}|{stat}")
                    if arr is None:
                        continue
                cols[f"{pid}|{stat}"] = arr[:n_store]
            meta.append({"pid": pid, "name": p["name"], "pos": p["pos"], "team": p["team"]})
    keys = list(cols.keys())
    mat = np.stack([np.clip(np.rint(cols[k]), 0, 65535).astype(np.uint16) for k in keys])
    return keys, mat, meta


def run_scenarios(rng, ti: dict, mu_m: float, mu_t: float, resid, consts, players_h, players_a, n: int = 5000,
                  recal: dict | None = None) -> list[dict]:
    """Escenarios 'jugador X fuera / X juega'. Solo redistribuye volumen entre compañeros (el marcador esperado NO cambia
    salvo que el usuario lo ajuste a mano en la app: no hay datos para validar cuánto vale cada ausencia)."""
    def simulate(inputs):
        s = SIM.simulate_game(np.random.default_rng(5), n, inputs["home"], inputs["away"], mu_m, mu_t, resid, consts)
        for side_ in ("home", "away"):
            RC.apply_to_side(s[side_], inputs[side_].players, recal or {}, np.random.default_rng(7))
        return s

    base = simulate(ti)
    out = []
    for side in ("home", "away"):
        T_ = ti[side]
        pl = T_.players
        top = pl[(pl["p_active"] > 0.2)].copy()
        top["use"] = top["tgt_share"] + top["car_share"] + (top["pos"] == "QB") * 1.0 * top["is_sched_qb"]
        for r in top.sort_values("use", ascending=False).head(4).itertuples():
            for label, pval in (("fuera", 0.0), ("juega", 1.0)):
                if (label == "fuera" and r.p_active <= 0.0) or (label == "juega" and r.p_active >= 0.97):
                    continue
                T2 = copy.deepcopy(T_)
                T2.players.loc[T2.players["pid"] == r.pid, "p_active"] = pval
                ti2 = dict(ti); ti2[side] = T2
                sc = simulate(ti2)
                effects = []
                for p in T2.players.itertuples():
                    if p.pid == r.pid or p.p_active <= 0.05:
                        continue
                    for stat in STATS_BY_POS.get(p.pos, []):
                        if stat in ("any_td", "int", "pass_att", "cmp"):
                            continue
                        a0, a1 = base[side].get(f"{p.pid}|{stat}"), sc[side].get(f"{p.pid}|{stat}")
                        ac0, ac1 = base[side].get(f"{p.pid}|active"), sc[side].get(f"{p.pid}|active")
                        if a0 is None or a1 is None or ac0 is None:
                            continue
                        m0 = float(a0[ac0 == 1].mean()) if (ac0 == 1).any() else 0.0
                        m1 = float(a1[ac1 == 1].mean()) if (ac1 == 1).any() else 0.0
                        if max(m0, m1) < (1.0 if stat.endswith("yds") else 0.3):
                            continue
                        effects.append({"pid": p.pid, "name": p.name, "pos": p.pos, "stat": stat, "base": m0, "scenario": m1})
                effects.sort(key=lambda e: -abs(e["scenario"] - e["base"]) / max(e["base"], 1))
                out.append({"pid": r.pid, "name": r.name, "team": T_.team, "pos": r.pos, "scenario": label, "effects": effects[:14]})
    return out


# ----------------------------------------------------------------------------- picks con líneas
def props_picks_for_game(gid: str, matchup: str, players: list[dict], lines: list[dict], cal: dict | None = None) -> list[dict]:
    by_norm = {OF.norm_name(p["name"]): p for p in players}
    picks = []
    for L in lines:
        if L["game_id"] != gid:
            continue
        p = by_norm.get(L["norm"])
        if not p or L["stat"] not in p["dists"]:
            continue
        dist, conf = p["dists"][L["stat"]], p["conf"][L["stat"]]["score"]
        for side, info in L["best"].items():
            pnv = None
            if L.get("p_over_novig") is not None:
                pnv = L["p_over_novig"] if side == "over" else 1 - L["p_over_novig"]
            anchor = p.get("anchor", {}).get(L["stat"], L["line"])      # una línea de casa también es de mercado
            s = PK.evaluate_prop(dist, L["stat"], L["line"], side, info["dec"], conf, pnv, anchor=anchor, cal=cal)
            picks.append({"game_id": gid, "matchup": matchup, "market": "prop", "player": p["name"], "pid": p["pid"], "team": p["team"],
                          "stat": L["stat"], "stat_label": RK.LABEL_STAT[L["stat"]], "side": side, "line": L["line"],
                          "book": info["book"], "odds_american": info["odds"], "odds_dec": info["dec"], "p_model": s["p_win"], "p_push": s["p_push"],
                          "p_lo": s["p_lo"], "p_market_novig": s["p_market_novig"], "edge": s["edge"], "ev": s["ev"], "ev_lo": s["ev_lo"],
                          "fair_american": s["fair_american"], "kelly": s["kelly"], "confidence": conf, "conf_nivel": p["conf"][L["stat"]]["nivel"],
                          "semaforo": s["semaforo"], "tier": s["tier"], "motivo": s["motivo"], "alertas": s["alertas"], "error_margin": s["error_margin"],
                          "n_books": L["n_books"]})
    return picks
