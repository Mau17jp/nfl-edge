"""Pipeline completo: descargar → ratings → modelos → simulaciones → picks → archivos para la app.

Uso (desde la carpeta del proyecto):
    python -m nfledge.pipeline                 # semana actual (+ la siguiente, solo a nivel de partido)
    python -m nfledge.pipeline --offline       # sin descargar datos nuevos (usa caché)
    python -m nfledge.pipeline --sims 5000     # simulaciones más rápidas (pruebas)
"""
from __future__ import annotations
import argparse
import json
import time
import warnings
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import config as CFG
from . import data_download as dd
from . import team_games as tg
from . import ratings as R
from . import game_model as GM
from . import game_predict as GP
from . import players as PL
from . import props_model as PM
from . import injuries as INJ
from . import week_inputs as WI
from . import simulate as SIM
from . import weather as WX
from . import picks as PK
from . import risk as RK
from . import odds_math as OM
from . import odds_fetch as OF
from . import ledger as LG
from . import news as NW
from . import teams as T
from . import export_web as EX
from . import export_excel as XL
from . import espn_lines as EL
from . import recalibrate as RC
from . import trends as TR
from . import trends_backtest as TB
from . import db as DB

warnings.filterwarnings("ignore")
WEB_DATA = CFG.WEB_DATA
MODELS = CFG.MODELS


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def load_json(p, default=None):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


# ----------------------------------------------------------------------------- estado base
def build_state(offline: bool, wx_backfill: int):
    if not offline:
        log("Descargando datos de nflverse…")
        dd.download_all(verbose=False)
    sched = dd.load("schedules")
    ctx = tg.build_game_context(sched)
    ctx = WX.attach_weather(ctx, backfill_max=wx_backfill, verbose=False)
    log("Ratings por equipo (walk-forward)…")
    tgm = R.attach_qb(tg.build_team_games(dd.load("pbp"), sched), ctx)
    eff = R.walk_forward_effects(tgm, ctx, first_season=CFG.FIRST_SEASON)
    elo = R.compute_elo(ctx)
    g = GM.build_game_table(ctx, eff, elo)
    g = GP.run_models(g)
    models = g.attrs.get("models")
    log("Capa de jugadores…")
    pg = PL.build_player_games(dd.load("player_stats"), ctx)
    pri = PL.compute_priors(pg)
    S = PL.decayed_state(pg)
    pgf = pd.concat([pg, PL.player_features(pg, S, pri)], axis=1)
    tv = PM.build_team_volume_table(pgf, ctx, eff)
    return dict(ctx=ctx, g=g, eff=eff, pg=pg, pgf=pgf, pri=pri, tv=tv, models=models)


def current_weeks(ctx: pd.DataFrame, n_extra: int = 1) -> list[tuple[int, int]]:
    fut = ctx[~ctx["played"] & (ctx["game_type"] == "REG")].sort_values(["season", "week"])
    if fut.empty:
        return []
    keys = list(dict.fromkeys(zip(fut["season"].astype(int), fut["week"].astype(int))))
    return keys[: 1 + n_extra]


# ----------------------------------------------------------------------------- partido
def _dec(x, default=-110.0):
    return OM.parse_odds(x if pd.notna(x) else default)


def game_markets(r, gg, pm, pt, conf_game, odds_live: dict | None) -> tuple[dict, list[dict]]:
    out = {}
    picks = []
    home, away = r["home_team"], r["away_team"]
    pw, pl_, pp = PK.moneyline_probs(pm)
    # --- moneyline
    if pd.notna(r["home_moneyline"]) and pd.notna(r["away_moneyline"]):
        dh, da = _dec(r["home_moneyline"]), _dec(r["away_moneyline"])
        nvh, nva, vig = OM.two_way_no_vig(dh, da)
        out["moneyline"] = {"home": PK.game_market_pick("ML " + home, pw, pp, dh, nvh, conf_game["score"]),
                            "away": PK.game_market_pick("ML " + away, pl_, pp, da, nva, conf_game["score"]), "vig": vig,
                            "home_odds": int(r["home_moneyline"]), "away_odds": int(r["away_moneyline"])}
    # --- spread
    if pd.notna(r["spread_line"]):
        hl = -float(r["spread_line"])
        dh, da = _dec(r["home_spread_odds"]), _dec(r["away_spread_odds"])
        nvh, nva, vig = OM.two_way_no_vig(dh, da)
        a, b, p = PK.spread_probs(pm, hl)
        out["spread"] = {"home_line": hl, "home": PK.game_market_pick(f"{home} {hl:+g}", a, p, dh, nvh, conf_game["score"]),
                         "away": PK.game_market_pick(f"{away} {-hl:+g}", b, p, da, nva, conf_game["score"]), "p_push": p, "vig": vig}
    # --- total
    if pd.notna(r["total_line"]):
        L = float(r["total_line"])
        do, du = _dec(r["over_odds"]), _dec(r["under_odds"])
        nvo, nvu, vig = OM.two_way_no_vig(do, du)
        o, u, p = PK.total_probs(pt, L)
        out["total"] = {"line": L, "over": PK.game_market_pick(f"Más de {L:g}", o, p, do, nvo, conf_game["score"]),
                        "under": PK.game_market_pick(f"Menos de {L:g}", u, p, du, nvu, conf_game["score"]), "p_push": p, "vig": vig}
    for mk in ("moneyline", "spread", "total"):
        if mk in out:
            for side in [s for s in out[mk] if s in ("home", "away", "over", "under")]:
                pk = out[mk][side]
                picks.append({"game_id": r["game_id"], "matchup": f"{away} @ {home}", "market": mk, "side": side, "selection": pk["mercado"],
                              "line": out[mk].get("home_line") if mk == "spread" and side == "home" else (-out[mk]["home_line"] if mk == "spread" else out[mk].get("line")),
                              "odds_dec": pk["odds_decimal"], "odds_american": pk["odds_american"], "p_model": pk["p_win"], "p_push": pk["p_push"],
                              "p_market_novig": pk["p_market_novig"], "edge": pk["edge"], "ev": pk["ev"], "ev_lo": pk["ev_lo"], "kelly": pk["kelly"],
                              "fair_american": pk["fair_american"], "confidence": conf_game["score"], "conf_nivel": conf_game["nivel"],
                              "semaforo": pk["semaforo"], "tier": pk["tier"], "motivo": pk["motivo"], "alertas": pk["alertas"], "book": "consenso nflverse"})
    return out, picks


def build_all(state: dict, args) -> dict:
    ctx, g, eff, pg, pgf, pri, tv = (state[k] for k in ("ctx", "g", "eff", "pg", "pgf", "pri", "tv"))
    now = datetime.now(timezone.utc)
    weeks = current_weeks(ctx, n_extra=1)
    if not weeks:
        raise SystemExit("No hay partidos pendientes en el calendario.")
    rng = np.random.default_rng(CFG.RANDOM_SEED)
    key_mult = GP.key_number_multipliers(g)
    resid = GP.residual_pairs(g)
    table = INJ.load_table()
    consts = None
    perf_props = load_json(MODELS / "props_backtest.json", {}) or {}
    perf_stats = perf_props.get("summary", {})
    recal = RC.load()                                   # corrección de sesgo de jugadores (ver recalibrate.py)
    market_cal = RC.load_market()                       # moderación frente a líneas reales (ver market_check.py)
    gbt = GP.game_backtest(g)
    skill_game = float(np.clip(0.35 + 5 * (gbt["margin"]["mae_market"] - gbt["margin"]["mae_model_final"]) / gbt["margin"]["mae_market"], 0, 1))
    metas = dd.meta()
    inj_ts = metas.get("injuries", {}).get("downloaded_utc") if isinstance(metas.get("injuries"), dict) else None
    age_h = 6.0
    if inj_ts:
        try:
            age_h = (now - pd.Timestamp(inj_ts).tz_convert("UTC").to_pydatetime()).total_seconds() / 3600
        except Exception:
            pass
    news = NW.fetch_news()
    # --- líneas externas
    budget = OF.Budget()
    games_list = ctx[~ctx["played"]][["game_id", "home_team", "away_team"]].to_dict("records")
    live_notes: list[str] = []
    events, notes = OF.fetch_events() if not args.no_odds else ([], ["Consulta de odds desactivada."])
    live_notes += notes
    props_lines = OF.load_manual() + OF.load_props_cache(now=now)
    if events:
        prop_markets = [m for m in (CFG.os.environ.get("ODDS_PROP_MARKETS", "") or "").split(",") if m] or OF.DEFAULT_PROP_MARKETS
        cur_games = set(ctx[(ctx["season"] == weeks[0][0]) & (ctx["week"] == weeks[0][1])]["game_id"])
        n_asked = 0
        for ev in events:
            gid = OF.match_event(ev, games_list)
            if gid not in cur_games:
                continue
            if not OF.props_due(budget, gid, ev["commence_time"], now):
                continue
            data, err = OF.fetch_event_props(ev["id"], prop_markets, budget)
            if err:
                live_notes.append(f"Props {gid}: {err}")
                if "presupuesto" in err or err.startswith("4"):
                    break
            else:
                new_rows = OF.normalize_props(data, gid)
                props_lines = [r for r in props_lines if r["game_id"] != gid or r["book"] == "manual"] + new_rows
                OF.save_props_cache(gid, new_rows, now)
                OF.mark_props_fetched(budget, gid, now)
                n_asked += 1
        live_notes.append(f"The Odds API: props pedidos para {n_asked} partido(s) en esta ejecución (solo se piden los que empiezan en ≤36 h y no se pidieron hace <20 h).")
    props_best = OF.best_and_consensus(props_lines) if props_lines else []

    # --- líneas de props de DraftKings (feed público de ESPN): solo semana actual y partidos sin jugar
    wk0 = ctx[(ctx["season"] == weeks[0][0]) & (ctx["week"] == weeks[0][1]) & ~ctx["played"].astype(bool)]
    sched = dd.load("schedules", [weeks[0][0]])
    ev_ids = {str(g_): str(int(float(e))) for g_, e in zip(sched["game_id"], sched["espn"]) if g_ in set(wk0["game_id"]) and pd.notna(e) and str(e).strip()}
    ros_ids = dd.load("rosters", [weeks[0][0]])
    id_map = {str(int(float(e))): str(g_) for e, g_ in zip(ros_ids["espn_id"], ros_ids["gsis_id"]) if pd.notna(e) and pd.notna(g_) and str(e).strip()}
    market_lines, line_notes = EL.get_lines(ev_ids, id_map, offline=args.offline)
    live_notes += line_notes
    manual_rows = OF.load_manual()

    out_weeks, all_picks, ledger_rows = [], [], []
    for (season, week) in weeks:
        is_current = (season, week) == weeks[0]
        gidx = season * 30 + week
        wk_ctx = ctx[(ctx["season"] == season) & (ctx["week"] == week) & (ctx["game_type"] == "REG")]
        up = wk_ctx
        gsub = g[g["game_id"].isin(up["game_id"]) & g["fin_m"].notna() & g["fin_t"].notna()]
        log(f"Semana {week} ({season}): {len(gsub)} partidos")
        inputs = {}
        rep = pd.DataFrame()
        if is_current:
            ros = dd.load("rosters", [season])
            if not ros.empty:
                ros = ros[ros["week"] == ros["week"].max()].copy()
                ros["team"] = ros["team"].map(T.norm)
            pg_before = pg[pg["gidx"] < gidx]
            unplayed = up[~up["played"]]
            fut = WI.add_future_rows(pg_before, unplayed, ros, season, week)
            rep = INJ.latest_report(season, week)
            tvm = {t: PM.fit_team_volume(tv[tv["gidx"] < gidx], t) for t in ("t_att", "t_car")}
            gs2 = gsub[gsub["game_id"].isin(unplayed["game_id"])]
            inputs = WI.build_inputs(pg_before, fut, pri, ctx, gs2, eff, tvm, tv[tv["gidx"] < gidx], rep, table, season, week)
        E = eff.get((season, week))
        dvp = EX.defense_vs_position(pg, season, gidx)
        games_out = []
        for r in up.sort_values(["gameday", "gametime"]).to_dict("records"):
            gid = r["game_id"]
            gg = gsub[gsub["game_id"] == gid]
            if gg.empty:
                continue
            gg = gg.iloc[0]
            home, away = r["home_team"], r["away_team"]
            ti = inputs.get(gid)
            n = CFG.N_SIMS if args.sims is None else args.sims
            if ti is not None:
                sim = SIM.simulate_game(rng, n, ti["home"], ti["away"], float(gg["fin_m"]), float(gg["fin_t"]), resid, consts)
                for side_ in ("home", "away"):
                    RC.apply_to_side(sim[side_], ti[side_].players, recal, np.random.default_rng(7))
                hp, ap = sim["home_pts"], sim["away_pts"]
            else:
                m, t, hp, ap = SIM.sample_scores(rng, n, float(gg["fin_m"]), float(gg["fin_t"]), resid)
                sim = None
            pm, pt = PK.margin_total_pmf(hp, ap, key_mult)
            mvals, tvals = np.arange(-60, 61), np.arange(0, 111)
            mu_m_sim, mu_t_sim = float((pm * mvals).sum()), float((pt * tvals).sum())
            # ---- partido: confianza
            qb_ps = []
            if ti is not None:
                for side in ("home", "away"):
                    q = EX._team_qb_p(ti[side].players)
                    qb_ps.append(q if q is not None else 0.9)
            flags = {"lineas_mercado": pd.notna(r["spread_line"]), "reporte_lesiones": bool(len(rep) and (rep["team"].isin([home, away]).any())),
                     "clima": bool(r["roof_closed"] >= 0.99 or pd.notna(r.get("wx_temp"))), "qb_confirmado": bool(min(qb_ps) >= 0.9) if qb_ps else False}
            comp = RK.components_game(n_games_season=max(0, week - 1), sd_total_ratio=float(np.sqrt(((pt * (tvals - mu_t_sim) ** 2).sum())) / max(mu_t_sim, 1)),
                                      model_vs_market=float(gg["pure_m"] - gg["mkt_m"]) if pd.notna(gg["mkt_m"]) else 3.0,
                                      qb_p_active=min(qb_ps) if qb_ps else 0.9, backtest_skill=skill_game, data_flags=flags, data_age_h=age_h if is_current else 48)
            conf_game = RK.cap_if_unproven(RK.confidence(comp, "game"), skill_game)
            markets, gpicks = game_markets(r, gg, pm, pt, conf_game, None)
            # ---- explicación
            try:
                expl_m = GP.explain_margin(g, gg.name, state["models"]["margin"])
                expl_t = GP.explain_total(g, gg.name, state["models"]["total"])
            except Exception:
                expl_m, expl_t = [], []
            row = {
                "id": gid, "season": season, "week": week, "home": home, "away": away, "prelim": not is_current,
                "kickoff_utc": r.get("kickoff_utc"), "gameday": r["gameday"], "gametime": r["gametime"],
                "status": "finalizado" if r["played"] else "pendiente", "home_score": r.get("home_score") if r["played"] else None,
                "away_score": r.get("away_score") if r["played"] else None,
                "venue": {"stadium": r["stadium"], "roof": r["roof"], "surface": r["surface"], "neutral": bool(r["neutral"]), "alt_ft": r["alt_ft"],
                          "roof_prob_closed": r["roof_closed"], "home_travel_km": r["home_travel_km"], "away_travel_km": r["away_travel_km"]},
                "weather": {"temp": r.get("wx_temp"), "wind": r.get("wx_wind"), "gust": r.get("wx_gust"), "precip": r.get("wx_precip"),
                            "snow": r.get("wx_snow"), "source": r.get("wx_source"), "fetched_at": r.get("wx_fetched_at")},
                "context": {"home_rest": r["home_rest"], "away_rest": r["away_rest"], "div": bool(r["div_game"]), "primetime": bool(r["primetime"]),
                            "short_home": bool(r["short_week_home"]), "short_away": bool(r["short_week_away"]),
                            "home_qb": r["home_qb_name"], "away_qb": r["away_qb_name"], "referee": r["referee"],
                            "home_coach": r["home_coach"], "away_coach": r["away_coach"]},
                "market": {"spread_home": None if pd.isna(r["spread_line"]) else -float(r["spread_line"]), "total": None if pd.isna(r["total_line"]) else float(r["total_line"]),
                           "ml_home": r["home_moneyline"], "ml_away": r["away_moneyline"], "p_home_novig": r["p_home_mkt"],
                           "source": "Consenso nflverse (líneas actuales/cierre)", "spread_odds": [r["home_spread_odds"], r["away_spread_odds"]],
                           "total_odds": [r["over_odds"], r["under_odds"]]},
                "model": {"mu_margin": float(gg["fin_m"]), "mu_total": float(gg["fin_t"]), "pure_margin": float(gg["pure_m"]), "pure_total": float(gg["pure_t"]),
                          "mean_margin_sim": mu_m_sim, "mean_total_sim": mu_t_sim, "p_home": markets.get("moneyline", {}).get("home", {}).get("p_win", PK.moneyline_probs(pm)[0]),
                          "p_home_raw": PK.moneyline_probs(pm)[0], "p_tie": PK.moneyline_probs(pm)[2],
                          "margin_pmf": [round(float(x), 5) for x in pm], "total_pmf": [round(float(x), 5) for x in pt],
                          "pts_home": float((hp).mean()), "pts_away": float((ap).mean()),
                          "top_scores": _top_scores(hp, ap), "sigma_margin": float(np.sqrt((pm * (mvals - mu_m_sim) ** 2).sum()))},
                "explain": {"margin": expl_m, "total": expl_t},
                "markets": markets, "confidence": conf_game, "flags": flags,
                "trends": {home: EX.team_trends(ctx, home, gidx), away: EX.team_trends(ctx, away, gidx)},
                "matchup": EX.matchup_table(E, home, away, r["home_qb_id"], r["away_qb_id"]),
                "vs_position": {home: dvp.get(away, {}), away: dvp.get(home, {})},      # lo que concede la defensa rival
                "news": [n_ for n_ in news["items"] if home in n_["teams"] or away in n_["teams"]][:8],
                "data_age_hours": age_h, "players": [], "scenarios": [], "sims": None, "recs": [],
            }
            # ---- jugadores, sims, escenarios (solo semana actual y partido pendiente)
            if ti is not None and sim is not None:
                mt_home = (hp - ap).astype(float)
                ph = EX.build_players("home", ti["home"], sim["home"], mt_home, pg, perf_stats,
                                      {"reporte": flags["reporte_lesiones"], "clima": flags["clima"], "roster": True}, age_h)
                pa = EX.build_players("away", ti["away"], sim["away"], -mt_home, pg, perf_stats,
                                      {"reporte": flags["reporte_lesiones"], "clima": flags["clima"], "roster": True}, age_h)
                row["players"] = ph + pa
                for p_ in row["players"]:           # ancla = línea de mercado ANTES de aplicar tu archivo manual
                    p_["anchor"] = {k: v["line"] for k, v in market_lines.get(gid, {}).get(p_["pid"], {}).items() if k in p_["dists"]}
                EL.merge_manual(market_lines, manual_rows, {gid: row["players"]})
                for p_ in row["players"]:
                    p_["lines"] = {k: v for k, v in market_lines.get(gid, {}).get(p_["pid"], {}).items() if k in p_["dists"]}
                pmap_ = {p_["pid"]: p_ for p_ in row["players"]}

                def _line(pid, stat, pmap_=pmap_):          # línea de mercado (o la de tu archivo si no hay)
                    p_ = pmap_.get(pid) or {}
                    a = (p_.get("anchor") or {}).get(stat)
                    return a if a is not None else ((p_.get("lines") or {}).get(stat) or {}).get("line")
                row["recs"] = TR.build([p_ for p_ in row["players"] if p_["p_active"] >= 0.4], _line, pg, dvp, {home: away, away: home}, gidx, {home: True, away: False})
                keys, mat, meta_cols = EX.sim_matrix(sim, ph, pa, CFG.N_SIMS_STORED if args.sims is None else min(CFG.N_SIMS_STORED, args.sims))
                SIMS_DIR = WEB_DATA / "sims"
                SIMS_DIR.mkdir(parents=True, exist_ok=True)
                (SIMS_DIR / f"{gid}.bin").write_bytes(mat.astype("<u2").tobytes())
                row["sims"] = {"file": f"data/sims/{gid}.bin", "n": int(mat.shape[1]), "cols": keys, "players": meta_cols}
                row["scenarios"] = EX.run_scenarios(rng, ti, float(gg["fin_m"]), float(gg["fin_t"]), resid, consts, ph, pa, n=4000, recal=recal)
                key_inj = [{"name": p["name"], "team": p["team"], "pos": p["pos"], "status": p["status"], "p_active": p["p_active"], "src": p["avail_src"]}
                           for p in sorted(row["players"], key=lambda p: -(p["tgt_share"] + p["car_share"] + (p["pos"] == "QB") * 0.5))
                           if 0.02 < p["p_active"] < 0.9 and (p["tgt_share"] + p["car_share"] > 0.08 or p["pos"] == "QB")]
                row["injuries_key"] = key_inj
                pp_ = EX.props_picks_for_game(gid, f"{away} @ {home}", row["players"], props_best, cal=market_cal)
                gpicks += pp_
            else:
                key_inj = []
                row["injuries_key"] = []
            row["arguments"] = EX.build_arguments(pd.Series(r), gg, expl_m, expl_t, key_inj, {"report": flags["reporte_lesiones"]})
            row["picks"] = gpicks
            games_out.append(row)
            if r["played"]:
                continue
            if is_current:
                all_picks += gpicks
        out_weeks.append({"season": season, "week": week, "prelim": not is_current, "games": games_out})
        # ---- ledger (solo semana actual y partidos pendientes)
        if is_current:
            for G in games_out:
                if G["status"] != "pendiente":
                    continue
                for pk in G["picks"]:
                    rec = pk["tier"] in ("VALOR POSIBLE", "VIGILAR")
                    is_home_ml = pk["market"] == "moneyline" and pk["side"] == "home"
                    if not (rec or is_home_ml):
                        continue
                    ledger_rows.append({"game_id": pk["game_id"], "season": season, "week": week, "market": pk["market"], "selection": pk["side"],
                                        "player": pk.get("player", ""), "stat": pk.get("stat", ""), "line": pk.get("line", ""), "odds_dec": pk["odds_dec"],
                                        "p_model": pk["p_model"], "p_push": pk["p_push"], "p_market_novig": pk.get("p_market_novig"), "ev": pk["ev"],
                                        "confidence": pk["confidence"], "tier": pk["tier"] if rec else "registro"})
    return dict(weeks=out_weeks, picks=all_picks, ledger_rows=ledger_rows, news=news, live_notes=live_notes, budget=budget, gbt=gbt,
                perf_props=perf_props, props_lines=len(props_best), now=now)


def _top_scores(hp, ap, k: int = 10):
    from collections import Counter
    c = Counter(zip(hp.tolist(), ap.tolist()))
    n = len(hp)
    return [{"home": a, "away": b, "p": v / n} for (a, b), v in c.most_common(k)]


# ----------------------------------------------------------------------------- escritura
def write_outputs(state: dict, res: dict):
    now = res["now"]
    ctx = state["ctx"]
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    (WEB_DATA / "games").mkdir(exist_ok=True)
    weeks_idx = []
    for w in res["weeks"]:
        for G in w["games"]:
            EX.write_json(G, WEB_DATA / "games" / f"{G['id']}.json")
        summary = []
        for G in w["games"]:
            summary.append({k: G[k] for k in ("id", "home", "away", "kickoff_utc", "gameday", "gametime", "status", "home_score", "away_score", "prelim")}
                           | {"model": {k: G["model"][k] for k in ("mu_margin", "mu_total", "p_home", "pts_home", "pts_away")},
                              "market": {k: G["market"][k] for k in ("spread_home", "total", "ml_home", "ml_away", "p_home_novig")},
                              "confidence": G["confidence"]["score"], "weather": G["weather"], "roof": G["venue"]["roof"],
                              "best_tier": _best_tier(G["picks"]), "n_players": len(G["players"]), "n_recs": len(G["recs"]), "recs": G["recs"],
                              "injuries_key": G.get("injuries_key", [])[:3]})
        EX.write_json({"season": w["season"], "week": w["week"], "prelim": w["prelim"], "games": summary}, WEB_DATA / f"week_{w['season']}_{w['week']}.json")
        weeks_idx.append({"season": w["season"], "week": w["week"], "prelim": w["prelim"], "n_games": len(summary),
                          "label": f"Semana {w['week']}" + (" (preliminar)" if w["prelim"] else "")})
    cur = [w for w in weeks_idx if not w["prelim"]]
    EX.write_json({"weeks": weeks_idx, "default": cur[0] if cur else weeks_idx[0]}, WEB_DATA / "index.json")
    # picks
    EX.write_json({"generated_utc": now.isoformat(timespec="seconds"), "picks": res["picks"]}, WEB_DATA / "picks.json")
    # noticias
    EX.write_json(res["news"], WEB_DATA / "news.json")
    # rendimiento
    EX.write_json(performance(state, res), WEB_DATA / "performance.json")
    # Excel y SQLite
    perf = performance(state, res)
    cur = [w for w in res["weeks"] if not w["prelim"]]
    if cur:
        try:
            XL.export_week({"weeks": cur, "picks": res["picks"]}, WEB_DATA / "export" / f"zona_edge_semana_{cur[0]['week']}.xlsx", perf)
        except Exception as e:                               # el Excel es un extra: no debe tumbar la actualización
            log("Excel no se pudo generar:", e)
    # meta
    metas = dd.meta()
    usage = OF.read_usage().get(OF._month(), {})
    EX.write_json({
        "app": CFG.APP_NAME, "generated_utc": now.isoformat(timespec="seconds"), "model_version": LG.model_version(),
        "n_sims": CFG.N_SIMS, "n_sims_stored": CFG.N_SIMS_STORED, "sources": {
            "nflverse": {"descripcion": "Calendario, líneas de consenso, jugadas, estadísticas, lesiones, snaps, plantillas", "actualizado": metas},
            "open_meteo": {"descripcion": "Clima (pronóstico y reanálisis histórico)", "url": "https://open-meteo.com"},
            "espn": {"descripcion": "Titulares y líneas de props de DraftKings (feed público)", "actualizado": res["news"].get("fetched_utc")},
            "the_odds_api": {"descripcion": "Líneas de casas de apuestas (opcional, con clave)", "activo": bool(CFG.ODDS_API_KEY),
                             "uso_mensual": usage, "presupuesto": CFG.ODDS_MONTHLY_BUDGET}},
        "notas_datos": res["live_notes"] + _gaps(),
        "weights_prop": RK.WEIGHTS_PROP, "weights_game": RK.WEIGHTS_GAME, "component_help": RK.COMPONENT_HELP,
        "error_margin": RK.MODEL_ERROR_MARGIN, "stat_labels": RK.LABEL_STAT, "market_cal": RC.load_market(), "trends_backtest": TB.load(),
        "selfcheck": _selfcheck(),
        "excel": f"data/export/zona_edge_semana_{cur[0]['week']}.xlsx" if cur else None,
    }, WEB_DATA / "meta.json")
    try:
        DB.save_run(res, load_json(WEB_DATA / "meta.json"))
    except Exception as e:                                   # la base es un extra: no debe tumbar la actualización
        log("SQLite no se pudo actualizar:", e)


def _best_tier(picks: list[dict]) -> str:
    order = ["VALOR POSIBLE", "VIGILAR", "NO BET", "EVITAR"]
    ts = [p["tier"] for p in picks]
    for t in order:
        if t in ts:
            return t
    return "NO BET"


def _gaps() -> list[str]:
    return [
        "Variables que NO existen en fuentes gratuitas y por tanto no se usan: pass-block/run-block win rate (PFF), tasa de blitz y presión, cobertura man/zone, DVOA.",
        "No hay histórico gratuito de líneas de props: el ROI de props no se puede verificar con backtest; solo se mide la calidad de las proyecciones.",
        "Líneas de apertura y CLV histórico no están disponibles gratis; el CLV se mide hacia adelante con el ledger.",
    ]


def _selfcheck() -> list[dict]:
    """Vectores de prueba para comprobar que el JS (app.js) y Python calculan lo mismo."""
    rng = np.random.default_rng(3)
    yards = PK.make_dist(rng.gamma(3, 25, 20000), "rec_yds")
    cnt = PK.make_dist(rng.poisson(5, 20000), "rec")
    out = []
    for d, lines in ((yards, [50.5, 75, 75.5]), (cnt, [4.5, 5, 6.5])):
        out.append({"dist": d, "cases": [{"line": L, "over": PK.over_push(d, L)[0], "push": PK.over_push(d, L)[1],
                                           "over_lo": PK.over_push(d, L, -0.1)[0], "over_hi": PK.over_push(d, L, 0.1)[0]} for L in lines]})
    return out


def performance(state: dict, res: dict) -> dict:
    g = state["g"]
    gbt = res["gbt"]
    bet = GP.bet_backtest(g)
    lg = LG.performance()
    return {
        "generated_utc": res["now"].isoformat(timespec="seconds"),
        "backtest_partidos": gbt, "backtest_apuestas": bet, "backtest_props": res["perf_props"], "ledger": lg,
        "hallazgos": [
            "El mercado (línea de cierre) predijo igual o mejor que nuestro modelo en 2022-2026: error absoluto del margen "
            f"{gbt['margin']['mae_market']:.2f} (mercado) vs {gbt['margin']['mae_model_final']:.2f} (modelo + mercado) vs {gbt['margin']['mae_model_pure']:.2f} (modelo solo).",
            "Apostar cada 'edge' del modelo en el histórico (spread y total, 2022+) tuvo ROI negativo: los edges grandes son ruido, no ventaja.",
            "Ninguna variable de contexto (descanso, viaje, clima, superficie, horario) mejoró de forma medible la predicción del margen.",
            "Las proyecciones de jugadores sí superan en error (MAE) a un promedio móvil simple en todas las estadísticas probadas, y sus intervalos están razonablemente calibrados; "
            "pero no se puede demostrar rentabilidad sin líneas históricas de props.",
        ],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--sims", type=int, default=None)
    ap.add_argument("--wx-backfill", type=int, default=0)
    ap.add_argument("--no-odds", action="store_true")
    ap.add_argument("--no-ledger", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    state = build_state(args.offline, args.wx_backfill)
    log("Simulando y construyendo picks…")
    res = build_all(state, args)
    if not args.no_ledger:
        n_new = LG.append_predictions(res["ledger_rows"], res["now"])
        n_set = LG.settle(state["ctx"], state["pg"])
        log(f"Ledger: {n_new} predicciones nuevas, {n_set} liquidadas")
    write_outputs(state, res)
    log(f"Listo en {time.time() - t0:.0f}s → {WEB_DATA}")


if __name__ == "__main__":
    main()
