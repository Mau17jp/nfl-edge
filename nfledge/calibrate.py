"""Backtest de las proyecciones de jugadores (walk-forward) → data/models/props_backtest.json.

Se corre de vez en cuando (p. ej. 1 vez al mes o tras cambiar el modelo); la app solo lee el resultado.
    python -m nfledge.calibrate
"""
from __future__ import annotations
import json
from datetime import datetime, timezone

from . import config as CFG
from . import pipeline as PLN
from . import props_backtest as PB
from . import recalibrate as RC
from . import market_check as MC
from . import trends_backtest as TB
from . import simulate as SIM


def confidence_validation(df) -> dict:
    """¿Los componentes del Confidence Score separan el error real? Error relativo medio por tercil de volatilidad (cv) y de
    historial (partidos efectivos). Si el score fuera decorativo, las tres columnas serían iguales."""
    import pandas as pd
    d = df[df["stat"].isin(["rec_yds", "rush_yds", "pass_yds", "rec", "tgt", "rush_att", "pass_att"])].copy()
    d["cv"] = d["sd"] / d["mean"].clip(lower=0.5)
    d["rel_err"] = (d["y"] - d["mean"]).abs() / d["mean"].clip(lower=1)
    out = {}
    for stat, g in d.groupby("stat"):
        g = g.copy()
        g["cv_t"] = pd.qcut(g["cv"], 3, labels=["bajo", "medio", "alto"], duplicates="drop")
        g["ge_t"] = pd.qcut(g["g_eff"], 3, labels=["poca", "media", "mucha"], duplicates="drop")
        out[stat] = {"error_rel_por_volatilidad": g.groupby("cv_t", observed=True)["rel_err"].mean().round(3).to_dict(),
                     "error_rel_por_muestra": g.groupby("ge_t", observed=True)["rel_err"].mean().round(3).to_dict()}
    return out


def main(n_sims: int = 1500, first_season: int = 2024):
    st = PLN.build_state(offline=True, wx_backfill=0)
    ctx = st["ctx"]
    done = ctx[ctx["played"] & (ctx["game_type"] == "REG") & (ctx["season"] >= first_season)]
    weeks = sorted(set(zip(done["season"].astype(int), done["week"].astype(int))))
    df = PB.run(ctx, st["g"], st["eff"], st["pgf"], st["pg"], st["pri"], st["tv"], weeks, n_sims=n_sims, verbose=False)
    out = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "n_sims": n_sims,
           "weeks": f"{weeks[0]} → {weeks[-1]}", "constants": SIM.DEFAULT_CONSTS,
           "summary": PB.summarize(df),
           "por_periodo": {f"{s}": PB.summarize(df[df.season == s]) for s in sorted(df.season.unique())},
           "validacion_confianza": confidence_validation(df)}
    p = CFG.MODELS / "props_backtest.json"
    p.write_text(json.dumps(out, indent=1, default=float))
    RC.save(df)                                            # corrección de sesgo con todos los datos disponibles
    df.to_csv(CFG.OUT / "props_backtest_rows.csv", index=False)
    print("guardado", p)
    try:
        MC.update(st, df)                                  # moderación frente a líneas reales (usa la red)
    except Exception as e:
        print("market_check no disponible:", type(e).__name__, e)
    try:
        TB.update(st)                                      # ¿han acertado los props por hit rate + matchup? (usa la red)
    except Exception as e:
        print("trends_backtest no disponible:", type(e).__name__, e)


if __name__ == "__main__":
    main()
