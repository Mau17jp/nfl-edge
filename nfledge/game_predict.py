"""Predicciones de partido: modelo puro + ensamble con el mercado, residuos OOS, push y atribución de factores."""
from __future__ import annotations
import numpy as np
import pandas as pd
from scipy.stats import norm

from . import game_model as GM
from .odds_math import american_to_decimal

MARGIN_FEATS = ["d_pass", "d_rush", "d_sr", "d_pts", "elo_diff", "hfa_flag"]
MARGIN_ALPHA = 200.0
TOTAL_FEATS = GM.TOTAL_SETS["full"]
TOTAL_ALPHA = 100.0

LABELS = {
    "d_pass": "EPA por pase (ataque+QB vs. defensa rival)", "d_rush": "EPA por carrera", "d_sr": "Success rate",
    "d_pts": "Puntos por partido ajustados por rival", "elo_diff": "Elo (incluye localía)", "hfa_flag": "Localía",
    "s_pts": "Puntos esperados de ambos ofensivos", "s_plays": "Ritmo combinado (jugadas)", "s_pass": "EPA aéreo combinado",
    "s_rush": "EPA terrestre combinado", "s_sr": "Success rate combinado", "roof_closed": "Techo cerrado / domo",
    "cold": "Frío", "hot": "Calor", "windy": "Viento", "alt_home": "Altitud (Denver)", "surface_turf": "Césped artificial",
    "div": "Partido divisional", "primetime": "Horario estelar", "is_thu": "Jueves", "h_pts": "Ofensiva local (puntos)",
    "a_pts": "Ofensiva visitante (puntos)", "h_plays": "Ritmo local", "a_plays": "Ritmo visitante",
    "short_week_home": "Semana corta local", "short_week_away": "Semana corta visitante", "bye_home": "Local viene de bye",
    "bye_away": "Visitante viene de bye",
}


def run_models(g: pd.DataFrame, start_season: int = 2020) -> pd.DataFrame:
    """Devuelve g con columnas: pure_m, pure_t, fin_m, fin_t (OOS para partidos jugados; final para los futuros)."""
    g = g.copy().sort_values(["gameday", "gametime"]).reset_index(drop=True)
    g["total"] = g["game_total"]
    g["mkt_m"] = g["spread_line"]
    g["mkt_t"] = g["total_line"]
    # --- puros, walk-forward (OOS) para el histórico
    g["pure_m"] = GM.walk_forward(g, "margin", MARGIN_FEATS, alpha=MARGIN_ALPHA, start_season=start_season)
    g["pure_t"] = GM.walk_forward(g, "total", TOTAL_FEATS, alpha=TOTAL_ALPHA, start_season=start_season)
    # --- finales (ensamble con mercado)
    g["fin_m"] = np.nan
    g["fin_t"] = np.nan
    for tgt, pure, mkt, fin in (("margin", "pure_m", "mkt_m", "fin_m"), ("total", "pure_t", "mkt_t", "fin_t")):
        sub = g[g[pure].notna() & g[mkt].notna()]
        p = GM.walk_forward(sub, tgt, [mkt, pure], alpha=1.0, start_season=start_season, min_train=300)
        g.loc[p.index, fin] = p
    # --- modelos finales (entrenados con todo lo jugado) para partidos aún no jugados
    played = g["played"]
    fut = g[~played]
    if len(fut):
        mp = GM.fit_final(g, "margin", MARGIN_FEATS, alpha=MARGIN_ALPHA)
        tp = GM.fit_final(g, "total", TOTAL_FEATS, alpha=TOTAL_ALPHA)
        g.loc[fut.index, "pure_m"] = mp.predict(fut[MARGIN_FEATS])
        g.loc[fut.index, "pure_t"] = tp.predict(fut[TOTAL_FEATS])
        for tgt, pure, mkt, fin in (("margin", "pure_m", "mkt_m", "fin_m"), ("total", "pure_t", "mkt_t", "fin_t")):
            tr = g[played & g[pure].notna() & g[mkt].notna() & g[tgt].notna()]
            sm = GM._make_model("ridge", 1.0).fit(tr[[mkt, pure]], tr[tgt])
            ok = fut[mkt].notna()
            g.loc[fut.index[ok], fin] = sm.predict(g.loc[fut.index[ok], [mkt, pure]])
            g.loc[fut.index[~ok], fin] = g.loc[fut.index[~ok], pure]       # sin línea de mercado → solo el modelo
        g.attrs["models"] = {"margin": mp, "total": tp}
    return g


def residual_pairs(g: pd.DataFrame, min_season: int = 2022) -> np.ndarray:
    d = g[g["played"] & g["fin_m"].notna() & g["fin_t"].notna() & (g["season"] >= min_season)]
    return np.column_stack([d["margin"] - d["fin_m"], d["total"] - d["fin_t"]])


def key_number_multipliers(g: pd.DataFrame) -> dict:
    """Frecuencia empírica de márgenes |k| relativa a la de márgenes vecinos (números clave: 3, 6, 7, 10, 14...)."""
    d = g[g["played"]]
    m = d["margin"].abs().astype(int)
    freq = m.value_counts(normalize=True).to_dict()
    mult = {}
    for k in range(1, 31):
        nb = [freq.get(j, 0) for j in (k - 2, k - 1, k + 1, k + 2) if j >= 1]
        base = np.mean(nb) if nb else freq.get(k, 0)
        raw = freq.get(k, 0) / base if base > 0 else 1.0
        full = k in (3, 6, 7, 10, 14)
        mult[k] = float(np.clip(raw if full else 1 + 0.5 * (raw - 1), 0.5, 2.6))
    return mult


def push_prob_spread(mu: float, sigma: float, line_home: float, mult: dict) -> float:
    """P(margen local == -línea) para líneas enteras (0 si la línea es .5)."""
    k = -line_home
    if abs(k - round(k)) > 1e-9:
        return 0.0
    dens = norm.pdf((k - mu) / sigma) / sigma
    return float(min(dens * mult.get(int(abs(round(k))), 1.0) if round(k) != 0 else dens * 1.0, 0.25))


def push_prob_total(mu: float, sigma: float, line: float) -> float:
    if abs(line - round(line)) > 1e-9:
        return 0.0
    return float(norm.pdf((line - mu) / sigma) / sigma)


def explain_margin(g: pd.DataFrame, row_idx, model) -> list[dict]:
    """Contribución (en puntos de margen) de cada variable del modelo puro de margen para un partido."""
    sc, rg = model.named_steps["standardscaler"], model.named_steps["ridge"]
    x = g.loc[[row_idx], MARGIN_FEATS].fillna(0.0).to_numpy()
    z = (x - sc.mean_) / sc.scale_
    contrib = (z * rg.coef_).ravel()
    return [{"var": f, "label": LABELS.get(f, f), "pts": float(c), "value": float(x[0][i])}
            for i, (f, c) in enumerate(zip(MARGIN_FEATS, contrib))]


def explain_total(g: pd.DataFrame, row_idx, model) -> list[dict]:
    sc, rg = model.named_steps["standardscaler"], model.named_steps["ridge"]
    x = g.loc[[row_idx], TOTAL_FEATS].fillna(0.0).to_numpy()
    z = (x - sc.mean_) / sc.scale_
    contrib = (z * rg.coef_).ravel()
    return [{"var": f, "label": LABELS.get(f, f), "pts": float(c), "value": float(x[0][i])}
            for i, (f, c) in enumerate(zip(TOTAL_FEATS, contrib))]


# ----------------------------------------------------------------------------- backtest de partidos
def game_backtest(g: pd.DataFrame, start_season: int = 2022) -> dict:
    """Métricas OOS vs mercado. Solo partidos jugados con modelo final y línea de cierre."""
    d = g[g["played"] & g["fin_m"].notna() & g["mkt_m"].notna() & (g["season"] >= start_season)].copy()
    out: dict = {"n_games": int(len(d)), "from_season": int(start_season)}
    y = d["margin"]
    def mae(p): return float((y - p).abs().mean())
    def rmse(p): return float(np.sqrt(((y - p) ** 2).mean()))
    out["margin"] = {
        "mae_market": mae(d["mkt_m"]), "rmse_market": rmse(d["mkt_m"]),
        "mae_model_pure": mae(d["pure_m"]), "rmse_model_pure": rmse(d["pure_m"]),
        "mae_model_final": mae(d["fin_m"]), "rmse_model_final": rmse(d["fin_m"]),
        "mae_naive_zero": float(y.abs().mean()),
    }
    dt = d[d["fin_t"].notna() & d["mkt_t"].notna()]
    yt = dt["total"]
    out["total"] = {
        "mae_market": float((yt - dt["mkt_t"]).abs().mean()), "mae_model_pure": float((yt - dt["pure_t"]).abs().mean()),
        "mae_model_final": float((yt - dt["fin_t"]).abs().mean()), "mae_naive_mean": float((yt - yt.mean()).abs().mean()),
        "n": int(len(dt)),
    }
    # prob de victoria
    sig = float((y - d["fin_m"]).std())
    out["sigma_margin"] = sig
    p_fin = norm.cdf(d["fin_m"] / sig)
    p_pure = norm.cdf(d["pure_m"] / float((y - d["pure_m"]).std()))
    res = (y > 0).astype(float).to_numpy()
    tie = (y == 0).to_numpy()
    d_ok = ~tie
    mk = d["p_home_mkt"]
    k = mk.notna().to_numpy() & d_ok
    out["win_prob"] = {
        "market": GM.metrics_binary(mk.to_numpy()[k], res[k]),
        "model_final": GM.metrics_binary(p_fin[k], res[k]),
        "model_pure": GM.metrics_binary(p_pure[k], res[k]),
        "base_rate": GM.metrics_binary(np.full(k.sum(), res[d_ok].mean()), res[k]),
    }
    # calibración (10 cajas) del modelo final
    cal = pd.DataFrame({"p": p_fin[k], "y": res[k]})
    cal["bin"] = pd.cut(cal["p"], [0, .2, .3, .4, .5, .6, .7, .8, 1.0])
    out["calibration"] = [{"bin": str(b), "n": int(len(x)), "p_mean": float(x["p"].mean()), "freq": float(x["y"].mean())}
                          for b, x in cal.groupby("bin", observed=True) if len(x) >= 20]
    return out


def bet_backtest(g: pd.DataFrame, start_season: int = 2022, thresholds=(0.0, 0.02, 0.04, 0.06)) -> dict:
    """ROI simulado apostando 1 unidad al lado donde el modelo ve ventaja vs la línea de cierre (spread/total/ML)."""
    d = g[g["played"] & g["fin_m"].notna() & g["mkt_m"].notna() & (g["season"] >= start_season)].copy()
    sig = float((d["margin"] - d["fin_m"]).std())
    sig_t = float((d["total"] - d["fin_t"]).std()) if d["fin_t"].notna().any() else 13.0
    mult = key_number_multipliers(g[g["season"] < start_season])
    rows = []
    for r in d.itertuples():
        # ---- spread (línea local = -spread_line)
        line_home = -r.spread_line
        mu = r.fin_m
        pp = push_prob_spread(mu, sig, line_home, mult)
        p_h_cont = 1 - norm.cdf((-line_home - mu) / sig)
        p_h = (1 - pp) * p_h_cont          # la masa de push se resta proporcionalmente de ambos lados
        p_a = (1 - pp) * (1 - p_h_cont)
        oh = american_to_decimal(r.home_spread_odds) if pd.notna(r.home_spread_odds) else 1.9091
        oa = american_to_decimal(r.away_spread_odds) if pd.notna(r.away_spread_odds) else 1.9091
        res_h = np.sign((r.margin + line_home))      # +1 gana local, -1 gana visitante, 0 push
        for side, p, o, won in (("home", p_h, oh, res_h > 0), ("away", p_a, oa, res_h < 0)):
            ev = p * (o - 1) - (1 - p - pp)
            rows.append(("spread", r.season, side, p, pp, o, ev, won, res_h == 0))
        # ---- total
        if pd.notna(r.fin_t) and pd.notna(r.total_line):
            ppt = push_prob_total(r.fin_t, sig_t, r.total_line)
            p_o = (1 - ppt) * (1 - norm.cdf((r.total_line - r.fin_t) / sig_t))
            p_u = 1 - ppt - p_o
            oo = american_to_decimal(r.over_odds) if pd.notna(r.over_odds) else 1.9091
            ou = american_to_decimal(r.under_odds) if pd.notna(r.under_odds) else 1.9091
            res_t = np.sign(r.total - r.total_line)
            for side, p, o, won in (("over", p_o, oo, res_t > 0), ("under", p_u, ou, res_t < 0)):
                ev = p * (o - 1) - (1 - p - ppt)
                rows.append(("total", r.season, side, p, ppt, o, ev, won, res_t == 0))
    b = pd.DataFrame(rows, columns=["market", "season", "side", "p", "pp", "odds", "ev", "won", "push"])
    # un solo lado por partido/mercado: el de mayor EV
    b["gid"] = np.repeat(np.arange(len(b) // 2), 2)[: len(b)]
    best = b.sort_values("ev", ascending=False).drop_duplicates(["market", "gid"])
    out = {}
    for mkt in ("spread", "total"):
        bm = best[best["market"] == mkt]
        rows_ = []
        for th in thresholds:
            sel = bm[bm["ev"] > th]
            n = len(sel)
            if n == 0:
                rows_.append({"min_ev": th, "n": 0})
                continue
            profit = np.where(sel["push"], 0.0, np.where(sel["won"], sel["odds"] - 1, -1.0))
            roi = float(profit.mean())
            se = float(profit.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")
            rows_.append({"min_ev": th, "n": int(n), "win_rate": float(sel["won"].mean()), "roi": roi,
                          "roi_ci95": [roi - 1.96 * se, roi + 1.96 * se], "units": float(profit.sum())})
        out[mkt] = rows_
    # referencia: apostar siempre al favorito / al over a ciegas (ROI esperado ≈ -4.5 % por el margen)
    out["blind_over"] = _blind(d, "over")
    return out


def _blind(d: pd.DataFrame, kind: str) -> dict:
    x = d[d["total_line"].notna() & d["total"].notna()]
    odds = x["over_odds"].map(lambda v: american_to_decimal(v) if pd.notna(v) else 1.9091)
    res = np.sign(x["total"] - x["total_line"])
    profit = np.where(res == 0, 0.0, np.where(res > 0, odds - 1, -1.0))
    n = len(x)
    return {"n": int(n), "roi": float(profit.mean()), "se": float(profit.std(ddof=1) / np.sqrt(n))}
