"""¿Han acertado los props recomendados por hit rate + matchup? Se mide contra las líneas de cierre reales de DraftKings.

    python -m nfledge.trends_backtest

Para cada línea de la temporada en curso se calcula lo que se HABRÍA recomendado con datos anteriores a ese partido
y se compara con el resultado real. Guarda un resumen en data/models/trends_backtest.json (lo muestra la app).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import config as CFG, export_web as EX, trends as TR

FILE = CFG.ROOT / "data" / "models" / "trends_backtest.json"
MIN_WEEK = 4                      # antes no hay partidos suficientes para medir el matchup


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / d, (c + r) / d)


def cases(ctx: pd.DataFrame, pg: pd.DataFrame, lines: dict, season: int) -> pd.DataFrame:
    gi = dict(zip(ctx["game_id"], ctx["season"] * 30 + ctx["week"]))
    wk = dict(zip(ctx["game_id"], ctx["week"]))
    pgi = pg.set_index(["pid", "game_id"])
    hist = {pid: d.sort_values("gidx") for pid, d in pg.groupby("pid")}
    dvp_cache: dict = {}
    rows = []
    for (gid, pid, stat), line in lines.items():
        if stat not in TR.STAT_COL or not TR.eligible(stat, line) or gid not in gi or (pid, gid) not in pgi.index:
            continue
        r = pgi.loc[(pid, gid)]
        r = r.iloc[0] if isinstance(r, pd.DataFrame) else r
        y = float(r[TR.STAT_COL[stat]])
        if y == line or TR.group_for(r["pos"], stat) is None:
            continue
        gx = gi[gid]
        if gx not in dvp_cache:
            dvp_cache[gx] = EX.defense_vs_position(pg, season, gx)
        h = hist[pid]
        h = h[h["gidx"] < gx]
        rate, _, n = TR.hit_rate(h[TR.STAT_COL[stat]], line)
        m = TR.matchup(dvp_cache[gx], r["opp"], r["pos"], stat)
        side, strength = TR.recommend(rate, m["ratio"] if m else None)
        rows.append({"week": int(wk[gid]), "stat": stat, "over": int(y > line), "hit_rate": rate, "ratio": m["ratio"] if m else np.nan,
                     "side": side})
    return pd.DataFrame(rows)


def summarize(d: pd.DataFrame, season: int) -> dict:
    d = d[d["week"] >= MIN_WEEK]
    r = d[d["side"].notna()].copy()
    r["hit"] = np.where(r["side"] == "over", r["over"] == 1, r["over"] == 0)
    base_over = float(d["over"].mean())
    out = {"season": season, "weeks": [int(d["week"].min()), int(d["week"].max())], "lines_evaluated": int(len(d)),
           "base_over": round(base_over, 4), "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
           "rule": "hit rate (últimos 8) y matchup de la defensa coinciden"}
    k, n = int(r["hit"].sum()), int(len(r))
    lo, hi = wilson(k, n)
    out["picks"] = {"n": n, "hit": round(k / max(n, 1), 4), "ci95": [round(lo, 4), round(hi, 4)]}
    for side in ("over", "under"):
        s = r[r["side"] == side]
        out[side] = {"n": int(len(s)), "hit": round(float(s["hit"].mean()), 4) if len(s) else None,
                     "base": round(base_over if side == "over" else 1 - base_over, 4)}
    mid = (out["weeks"][0] + out["weeks"][1]) // 2
    out["halves"] = {"first": round(float(r[r["week"] <= mid]["hit"].mean()), 4), "second": round(float(r[r["week"] > mid]["hit"].mean()), 4)}
    x = d.dropna(subset=["hit_rate"])
    out["hit_rate_only"] = {"n": int(len(x)), "over_when_high": round(float(x[x["hit_rate"] >= TR.HIT_HI]["over"].mean()), 4),
                            "over_when_low": round(float(x[x["hit_rate"] <= TR.HIT_LO]["over"].mean()), 4)}
    y = d.dropna(subset=["ratio"])
    out["matchup_only"] = {"n": int(len(y)), "over_when_soft_defense": round(float(y[y["ratio"] >= TR.MATCH_HI]["over"].mean()), 4),
                           "over_when_tough_defense": round(float(y[y["ratio"] <= TR.MATCH_LO]["over"].mean()), 4)}
    return out


def update(state: dict, season: int | None = None) -> dict | None:
    from . import market_check as MC
    ctx, pg = state["ctx"], state["pg"]
    season = season or int(ctx.loc[ctx["played"], "season"].max())
    lines, _ = MC.closing_lines(ctx, season)
    if len(lines) < 1000:
        print(f"trends_backtest: solo {len(lines)} líneas; se conserva el resumen anterior")
        return None
    out = summarize(cases(ctx, pg, lines, season), season)
    FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("trends_backtest:", json.dumps(out, ensure_ascii=False))
    return out


def load() -> dict | None:
    try:
        return json.loads(FILE.read_text())
    except Exception:
        return None


if __name__ == "__main__":
    from . import pipeline as PLN
    update(PLN.build_state(offline=True, wx_backfill=0))
