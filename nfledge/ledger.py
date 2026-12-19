"""Registro (ledger) de predicciones: solo se AÑADE, nunca se reescribe el pasado.

Cada predicción se guarda con fecha/hora de emisión, versión del modelo y las probabilidades del momento, de modo que luego
se pueda medir con honestidad: calibración, Brier, ROI hipotético, CLV (línea tomada vs. línea de cierre).
Este programa NO apuesta; "ROI" = resultado hipotético de seguir cada pick a 1 unidad.
"""
from __future__ import annotations
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as CFG

PRED_FILE = CFG.LEDGER / "predictions.csv"
COLS = ["pred_id", "issued_utc", "model_version", "game_id", "season", "week", "market", "selection", "player", "stat",
        "line", "odds_dec", "p_model", "p_push", "p_market_novig", "ev", "confidence", "tier", "closing_line", "result",
        "settled_utc", "profit_units"]


def model_version() -> str:
    """Versión = hash de los archivos de modelo (cambia si cambia el código del modelo)."""
    h = hashlib.sha1()
    for f in sorted((Path(__file__).parent).glob("*.py")):
        if f.name in ("pipeline.py", "export_web.py", "ledger.py", "news.py", "odds_fetch.py"):
            continue
        h.update(f.read_bytes())
    return "v" + h.hexdigest()[:8]


def _load() -> pd.DataFrame:
    if PRED_FILE.exists():
        return pd.read_csv(PRED_FILE)
    return pd.DataFrame(columns=COLS)


def append_predictions(rows: list[dict], issued: datetime | None = None) -> int:
    """Añade filas nuevas que NO existan ya (misma clave: partido+mercado+selección+jugador+línea en la misma semana)."""
    issued = issued or datetime.now(timezone.utc)
    cur = _load()
    seen = set(cur["pred_id"]) if len(cur) else set()
    new = []
    for r in rows:
        key = f"{r['game_id']}|{r['market']}|{r['selection']}|{r.get('player','')}|{r.get('stat','')}|{r.get('line','')}"
        pid = hashlib.sha1(key.encode()).hexdigest()[:12]
        if pid in seen:
            continue
        seen.add(pid)
        new.append({"pred_id": pid, "issued_utc": issued.isoformat(timespec="seconds"), "model_version": model_version(),
                    **{k: r.get(k) for k in COLS if k not in ("pred_id", "issued_utc", "model_version", "closing_line", "result",
                                                               "settled_utc", "profit_units")}})
    if new:
        PRED_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_header = not PRED_FILE.exists()
        with open(PRED_FILE, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            if write_header:
                w.writeheader()
            for n in new:
                w.writerow({c: n.get(c, "") for c in COLS})
    return len(new)


def settle(ctx: pd.DataFrame, pg: pd.DataFrame) -> int:
    """Liquida predicciones pendientes con resultados reales (marcadores y estadísticas de jugadores)."""
    df = _load()
    if df.empty:
        return 0
    n = 0
    for c in ("result", "settled_utc"):                    # columnas de texto (si estaban vacías pandas las lee como float)
        df[c] = df[c].astype(object)
    df["profit_units"] = df["profit_units"].astype(float)
    played = ctx[ctx["played"]].set_index("game_id")
    pgi = pg.set_index(["game_id", "pid"]) if len(pg) else None
    stat_col = {"pass_yds": "pyds", "pass_att": "att", "cmp": "cmp", "pass_td": "ptd", "int": "int", "rush_yds": "ryds",
                "rush_att": "car", "rec": "rec", "rec_yds": "recyds", "tgt": "tgt"}
    for i, r in df[df["result"].isna() | (df["result"] == "")].iterrows():
        gid = r["game_id"]
        if gid not in played.index:
            continue
        g = played.loc[gid]
        res = None
        if r["market"] == "moneyline":
            m = g["home_score"] - g["away_score"]
            win = (m > 0) if r["selection"] == "home" else (m < 0)
            res = "push" if m == 0 else ("win" if win else "loss")
        elif r["market"] == "spread":
            m = g["home_score"] - g["away_score"]
            v = (m + float(r["line"])) if r["selection"] == "home" else (-m - float(r["line"]))
            res = "push" if abs(v) < 1e-9 else ("win" if v > 0 else "loss")
        elif r["market"] == "total":
            t = g["home_score"] + g["away_score"]
            d = t - float(r["line"])
            d = d if r["selection"] == "over" else -d
            res = "push" if abs(d) < 1e-9 else ("win" if d > 0 else "loss")
        elif r["market"] == "prop" and pgi is not None:
            sub = pg[(pg["game_id"] == gid) & (pg["name"] == r["player"])]
            if len(sub) == 0:
                res = "void"                                  # no jugó / sin registro: se anula
            else:
                s = sub.iloc[0]
                if r["stat"] == "any_td":
                    v = float(s["rectd"] + s["rtd"] > 0) - 0.5
                else:
                    v = float(s[stat_col[r["stat"]]]) - float(r["line"])
                v = v if r["selection"] == "over" else -v
                res = "push" if abs(v) < 1e-9 else ("win" if v > 0 else "loss")
        if res:
            od = float(r["odds_dec"])
            profit = {"win": od - 1, "loss": -1.0, "push": 0.0, "void": 0.0}[res]
            df.loc[i, ["result", "settled_utc", "profit_units"]] = [res, datetime.now(timezone.utc).isoformat(timespec="seconds"), profit]
            n += 1
    if n:
        df.to_csv(PRED_FILE, index=False)
    return n


def performance(ctx: pd.DataFrame | None = None) -> dict:
    """Métricas del ledger real (solo predicciones emitidas ANTES del partido)."""
    df = _load()
    out = {"n_total": int(len(df)), "n_settled": 0, "por_mercado": {}, "nota": ""}
    if df.empty:
        out["nota"] = "Aún no hay predicciones registradas. El historial real se construye semana a semana."
        return out
    s = df[df["result"].isin(["win", "loss", "push"])].copy()
    out["n_settled"] = int(len(s))
    if s.empty:
        out["nota"] = "Hay predicciones registradas pero todavía no se han liquidado."
        return out
    s["profit_units"] = s["profit_units"].astype(float)
    s["p_model"] = s["p_model"].astype(float)
    for mk, d in list(s.groupby("market")) + [("todos", s)]:
        w = d[d["result"] != "push"]
        y = (w["result"] == "win").astype(float)
        roi = d["profit_units"].mean()
        se = d["profit_units"].std(ddof=1) / np.sqrt(len(d)) if len(d) > 1 else np.nan
        cum = d.sort_values("issued_utc")["profit_units"].cumsum()
        dd_ = float((cum - cum.cummax()).min()) if len(cum) else 0.0
        bins = pd.cut(w["p_model"], [0, .4, .5, .6, .7, 1.0])
        calib = [{"bin": str(b), "n": int(len(g)), "p_pred": float(g["p_model"].mean()), "p_real": float((g["result"] == "win").mean())}
                 for b, g in w.groupby(bins, observed=True) if len(g)]
        out["por_mercado"][mk] = {"n": int(len(d)), "hit_rate": float(y.mean()) if len(y) else None, "roi": float(roi),
                                  "roi_se": float(se) if se == se else None, "max_drawdown_units": dd_,
                                  "brier": float(((w["p_model"] - y) ** 2).mean()) if len(w) else None, "calibracion": calib}
    c = s.dropna(subset=["closing_line"])
    out["clv_n"] = int(len(c))
    return out
