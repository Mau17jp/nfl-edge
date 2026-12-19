"""Exporta la semana a Excel (.xlsx): partidos, picks, proyecciones de jugadores y rendimiento histórico."""
from __future__ import annotations
from pathlib import Path

import pandas as pd

from . import risk as RK


def export_week(res: dict, out: Path, perf: dict | None = None) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    games, plays = [], []
    for w in res["weeks"]:
        for G in w["games"]:
            m, mk = G["model"], G["market"]
            games.append({"Semana": G["week"], "Partido": f'{G["away"]} @ {G["home"]}', "Kickoff (UTC)": G["kickoff_utc"], "Estado": G["status"],
                          "Margen modelo (local)": round(m["mu_margin"], 2), "Total modelo": round(m["mu_total"], 2), "P(gana local) modelo": round(m["p_home"], 4),
                          "P(gana local) mercado sin vig": mk["p_home_novig"], "Handicap local": mk["spread_home"], "Total mercado": mk["total"],
                          "Confidence Score": G["confidence"]["score"], "Preliminar": G["prelim"]})
            for p in G["players"]:
                for stat, d in p["dists"].items():
                    plays.append({"Partido": f'{G["away"]} @ {G["home"]}', "Jugador": p["name"], "Equipo": p["team"], "Pos": p["pos"],
                                  "P(juega)": round(p["p_active"], 3), "Estadística": RK.LABEL_STAT[stat], "Proyección (media si juega)": d["mean"], "Desv. est.": d["sd"],
                                  "Confidence": p["conf"][stat]["score"]})
    picks = pd.DataFrame([{"Partido": p["matchup"], "Mercado": p["market"], "Pick": p.get("selection") or f'{p.get("player")} {p["side"]} {p["line"]}',
                           "Casa": p.get("book"), "Cuota americana": p.get("odds_american"), "Prob. modelo": round(p["p_model"], 4), "Prob. push": round(p.get("p_push") or 0, 4),
                           "Prob. mercado sin vig": p.get("p_market_novig"), "Edge": round(p["edge"], 4), "EV": round(p["ev"], 4), "Confidence": p["confidence"],
                           "Semáforo": p["semaforo"]["color"], "Clasificación": p["tier"], "Alertas": " | ".join(p.get("alertas", []))} for p in res["picks"]])
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        pd.DataFrame(games).to_excel(xw, sheet_name="Partidos", index=False)
        picks.to_excel(xw, sheet_name="Picks", index=False)
        pd.DataFrame(plays).to_excel(xw, sheet_name="Proyecciones jugadores", index=False)
        if perf:
            b = perf["backtest_partidos"]
            pd.DataFrame([{"Predictor": "Mercado (cierre)", "MAE margen": b["margin"]["mae_market"], "MAE total": b["total"]["mae_market"], "Brier": b["win_prob"]["market"]["brier"]},
                          {"Predictor": "Modelo + mercado", "MAE margen": b["margin"]["mae_model_final"], "MAE total": b["total"]["mae_model_final"], "Brier": b["win_prob"]["model_final"]["brier"]},
                          {"Predictor": "Modelo solo", "MAE margen": b["margin"]["mae_model_pure"], "MAE total": b["total"]["mae_model_pure"], "Brier": b["win_prob"]["model_pure"]["brier"]}]
                         ).to_excel(xw, sheet_name="Backtest partidos", index=False)
        for name, df in (("Partidos", None), ("Picks", None), ("Proyecciones jugadores", None), ("Backtest partidos", None)):
            if name in xw.book.sheetnames:
                ws = xw.book[name]
                for col in ws.columns:
                    ws.column_dimensions[col[0].column_letter].width = min(48, max(10, max(len(str(c.value or "")) for c in col[:60]) + 2))
                ws.freeze_panes = "A2"
    return out
