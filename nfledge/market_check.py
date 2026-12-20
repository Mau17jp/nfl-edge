"""Compara el modelo con líneas reales de DraftKings y resultados reales, y ajusta cuánto moderar sus probabilidades.

    python -m nfledge.market_check

Usa las líneas de cierre de la temporada en curso (sin movimientos en vivo) y la corrección de sesgo aprendida de
temporadas anteriores. Ajusta P_final = sigmoide(a + b·logit(P_modelo)) y guarda
a y b en data/models/recalibration.json. Con pocos casos no cambia nada.
"""
from __future__ import annotations
import json
import time

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from . import data_download as dd, espn_lines as EL, props_backtest as PB, recalibrate as RC

MIN_CASES = 1000
# Las horas "lastUpdated" del feed van ~3 h adelantadas: en partidos de 2026 el último cambio cae en kickoff + 3 h y hay
# horas "en el futuro" para partidos aún sin jugar. Sin restarlas se descartarían líneas válidas como si fueran en vivo.
STAMP_SHIFT = pd.Timedelta(hours=3)
TOLERANCE = pd.Timedelta(minutes=20)


def is_pregame(item: dict, kickoff: pd.Timestamp) -> bool:
    stamp = item.get("lastUpdated")
    return bool(stamp) and pd.Timestamp(stamp) - STAMP_SHIFT <= kickoff + TOLERANCE


def closing_lines(ctx: pd.DataFrame, season: int) -> tuple[dict, list[tuple[int, int]]]:
    """{(game_id, pid, stat): línea de cierre} de los partidos ya jugados."""
    done = ctx[(ctx["season"] == season) & ctx["played"] & (ctx["game_type"] == "REG")]
    sch = dd.load("schedules", [season])
    ev = dict(zip(sch["game_id"], sch["espn"]))
    ros = dd.load("rosters", [season])
    id_map = {str(int(float(e))): str(g) for e, g in zip(ros["espn_id"], ros["gsis_id"]) if pd.notna(e) and pd.notna(g) and str(e).strip()}
    lines, failed = {}, 0
    for r in done.itertuples():
        e = ev.get(r.game_id)
        if pd.isna(e) or not str(e).strip():
            continue
        try:
            items = EL.fetch_event(str(int(float(e))))
        except Exception:
            failed += 1
            if failed > 10:
                raise
            continue
        kickoff = pd.to_datetime(r.kickoff_utc, utc=True)
        pre = [i for i in items if is_pregame(i, kickoff)]
        for pid, stats in EL.parse_items(pre, id_map)[0].items():
            for stat, v in stats.items():
                lines[(r.game_id, pid, stat)] = v["line"]
        time.sleep(0.2)                                     # sin prisas con un feed público
    return lines, sorted({(season, int(w)) for w in done["week"]})


def fit_market(rows: pd.DataFrame) -> dict:
    """rows: backtest con columnas line, y, p_over_cal, p_push_cal, week."""
    d = rows[rows["line"].notna() & (rows["y"] != rows["line"])].copy()
    over = (d["y"] > d["line"]).astype(int).to_numpy()
    p = np.clip(d["p_over_cal"] / np.clip(1 - d["p_push_cal"], 1e-9, None), 0.02, 0.98).to_numpy()
    x = np.log(p / (1 - p)).reshape(-1, 1)

    def fit(mask):
        m = LogisticRegression(C=1e6, max_iter=1000).fit(x[mask], over[mask])
        return float(m.intercept_[0]), float(m.coef_[0][0])

    weeks = np.sort(d["week"].unique())
    first = d["week"].to_numpy() <= weeks[len(weeks) // 2]
    a1, b1 = fit(first)                                     # prueba honesta: ajustar con la 1ª mitad, medir en la 2ª
    q = 1 / (1 + np.exp(-(a1 + b1 * x[~first, 0])))
    a, b = fit(np.ones(len(d), bool))
    return {"a": round(a, 4), "b": round(b, 4), "n": int(len(d)), "weeks": [int(weeks[0]), int(weeks[-1])],
            "over_rate": round(float(over.mean()), 4), "model_over": round(float(p.mean()), 4),
            "brier_coin": 0.25, "brier_model": round(float(np.mean((p[~first] - over[~first]) ** 2)), 4),
            "brier_final": round(float(np.mean((q - over[~first]) ** 2)), 4), "source": "líneas de cierre de DraftKings"}


def update(state: dict, rows_hist: pd.DataFrame, n_sims: int = 3000) -> dict | None:
    """rows_hist: filas del backtest normal (para la corrección de sesgo de temporadas anteriores)."""
    season = int(state["ctx"].loc[state["ctx"]["played"], "season"].max())
    lines, weeks = closing_lines(state["ctx"], season)
    if len(lines) < MIN_CASES:
        print(f"market_check: solo {len(lines)} líneas; se conservan los coeficientes anteriores")
        return None
    cal = RC.fit(rows_hist[rows_hist["season"] < season])
    df = PB.run(state["ctx"], state["g"], state["eff"], state["pgf"], state["pg"], state["pri"], state["tv"], weeks,
                n_sims=n_sims, verbose=False, lines=lines, recal=cal)
    if "line" not in df or df["line"].notna().sum() < MIN_CASES:
        print("market_check: pocos casos con resultado; se conservan los coeficientes anteriores")
        return None
    out = fit_market(df)
    data = json.loads(RC.FILE.read_text()) if RC.FILE.exists() else {"stats": cal}
    data["market"] = out
    RC.FILE.write_text(json.dumps(data))
    print("market_check:", out)
    return out


if __name__ == "__main__":
    from . import config as CFG, pipeline as PLN
    st = PLN.build_state(offline=True, wx_backfill=0)
    update(st, pd.read_csv(CFG.OUT / "props_backtest_rows.csv") if (CFG.OUT / "props_backtest_rows.csv").exists()
           else PB.run(st["ctx"], st["g"], st["eff"], st["pgf"], st["pg"], st["pri"], st["tv"],
                       sorted({(int(a), int(b)) for a, b in zip(st["ctx"]["season"], st["ctx"]["week"]) if 2024 <= a < st["ctx"]["season"].max()}),
                       n_sims=1500, verbose=False))
