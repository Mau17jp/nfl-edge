"""Simulación Monte Carlo conjunta de un partido (marcador + jugadores) con consistencia interna.

Flujo (todo vectorizado, n simulaciones a la vez):
  1. Marcador (local, visitante): margen y total del modelo + residuos históricos fuera de muestra (bootstrap) →
     conserva la forma real (colas, correlación margen/total).
  2. Por equipo: puntos → (touchdowns, field goals). Game script: el margen final mueve intentos de pase y acarreos.
  3. Disponibilidad de cada jugador (Bernoulli con su probabilidad de jugar); las cuotas se renormalizan entre
     los disponibles (si el WR1 no juega, se reparten sus targets).
  4. Targets → recepciones (binomial por catch rate) → yardas (gamma, sobredispersión realista).
     Yardas y TD del QB = suma de lo que producen sus receptores (nunca hay incompatibilidades).
  5. Acarreos → yardas (gamma) y TD de carrera; TD totales del equipo = los que implica su marcador.
  6. Un factor latente de eficiencia (correlacionado con los puntos) mueve a todo el equipo a la vez.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
import pandas as pd

DEFAULT_CONSTS = {
    "att_slope": -0.175, "att_sd": 7.46, "car_slope": 0.295, "car_sd": 6.17, "eps_corr": -0.15,
    "tgt_ratio": 1.0, "rho_pass": 0.60, "rho_rush": 0.28,
    "rec_shape": 1.56,      # forma gamma de yardas por recepción (CV ~0.8)
    "rush_shape": 0.45,     # forma gamma de yardas por acarreo (CV ~1.5)
    "eta_ypr": 0.10, "eta_ypc": 0.08, "eta_catch": 0.05,
    "fg_lambda": 1.7, "xp_pct": 0.94, "oth_floor": 0.03, "qb_primary_share": 0.975,
    "dm_tgt": 45.0, "dm_car": 12.0,        # concentración Dirichlet (menor = más dispersión de cuotas)
    "oth_ypr": 10.0, "oth_catch": 0.64, "oth_ypc": 4.2,
}


@dataclass
class TeamInput:
    team: str
    opp: str
    mu_att: float
    mu_car: float
    margin_exp: float                  # margen esperado del equipo (perspectiva propia)
    f_pass: float = 1.0
    f_rush: float = 1.0
    fg_lambda: float = 1.7
    players: pd.DataFrame = field(default_factory=pd.DataFrame)
    # columnas: pid, name, pos, p_active, tgt_share, car_share, catch, ypr, rectd_rate, ypc, rushtd_rate,
    #           (QB) cmp_pct, ypc_qb, ptd_rate, int_rate, sack_rate, qb_rank (0 = titular)
    oth_tgt: float = 0.05
    oth_car: float = 0.04


# ----------------------------------------------------------------------------- marcador
def sample_scores(rng: np.random.Generator, n: int, mu_margin: float, mu_total: float, resid: np.ndarray | None,
                  sd_margin: float = 12.9, sd_total: float = 13.0):
    """Devuelve (margen_continuo, total_continuo, pts_local_int, pts_visit_int). resid: array (m,2) [margen, total]."""
    if resid is not None and len(resid) >= 200:
        ix = rng.integers(0, len(resid), n)
        rm, rt = resid[ix, 0], resid[ix, 1]
    else:
        rm = rng.normal(0, sd_margin, n)
        rt = rng.normal(0, sd_total, n)
    m = mu_margin + rm
    t = np.maximum(mu_total + rt, 6.0)
    hp = np.clip((t + m) / 2, 0, None)
    ap = np.clip((t - m) / 2, 0, None)
    return m, t, np.rint(hp).astype(int), np.rint(ap).astype(int)


def _fg_table(lam: float, max_f: int = 9, max_p: int = 80) -> np.ndarray:
    """P(F field goals | puntos P): peso Poisson(F; lam) restringido a 3F <= P."""
    from math import exp, factorial
    tab = np.zeros((max_p + 1, max_f + 1))
    for P in range(max_p + 1):
        ws = np.array([exp(-lam) * lam ** F / factorial(F) if 3 * F <= P else 0.0 for F in range(max_f + 1)])
        tab[P] = ws / ws.sum()
    return tab


TD_POINTS = 6.94      # puntos por touchdown ofensivo incluyendo extra (≈ 6 + 0.94 PAT; calibrable)


def decompose_points(rng, pts: np.ndarray, lam: float):
    """Puntos → (touchdowns, field goals). TD = (P-3F)/6.94 con redondeo aleatorizado (conserva la esperanza)."""
    tab = _fg_table(lam)
    P = np.clip(pts, 0, tab.shape[0] - 1)
    u = rng.random(len(P))
    cum = np.cumsum(tab[P], axis=1)
    F = np.minimum((cum < u[:, None]).sum(axis=1), tab.shape[1] - 1)
    x = np.maximum(pts - 3 * F, 0) / TD_POINTS
    T_ = np.floor(x + rng.random(len(P))).astype(int)
    return T_, F.astype(int)


def _dirichlet_rows(rng, p: np.ndarray, conc: float) -> np.ndarray:
    """Perturba las cuotas por simulación (Dirichlet con concentración `conc`): sobredispersión realista."""
    if not conc or conc > 1e5:
        return p
    g = rng.gamma(np.maximum(p * conc, 1e-3), 1.0)
    g = np.where(p > 0, g, 0.0)               # quien tiene cuota 0 (no juega) NO recibe volumen
    return g / g.sum(axis=1, keepdims=True)


# ----------------------------------------------------------------------------- equipo
def simulate_team(rng: np.random.Generator, n: int, T: TeamInput, pts: np.ndarray, margin_team: np.ndarray,
                  mu_pts: float, sd_pts: float, C: dict | None = None) -> dict:
    C = {**DEFAULT_CONSTS, **(C or {})}
    pl = T.players.reset_index(drop=True)
    qbs = pl[pl["pos"] == "QB"].sort_values("qb_rank").reset_index(drop=True)
    sk = pl[pl["pos"] != "QB"].reset_index(drop=True)
    out: dict[str, np.ndarray] = {}

    z = (pts - mu_pts) / max(sd_pts, 1e-6)
    eta_p = C["rho_pass"] * z + np.sqrt(1 - C["rho_pass"] ** 2) * rng.standard_normal(n)
    eta_r = C["rho_rush"] * z + np.sqrt(1 - C["rho_rush"] ** 2) * rng.standard_normal(n)

    # game script → volumen del equipo
    e1 = rng.standard_normal(n)
    e2 = C["eps_corr"] * e1 + np.sqrt(1 - C["eps_corr"] ** 2) * rng.standard_normal(n)
    dm = margin_team - T.margin_exp
    A = np.rint(np.clip(T.mu_att + C["att_slope"] * dm + C["att_sd"] * e1, 12, 70)).astype(int)
    R = np.rint(np.clip(T.mu_car + C["car_slope"] * dm + C["car_sd"] * e2, 8, 55)).astype(int)
    out["team_att"], out["team_car"] = A, R

    # touchdowns / FG implicados por el marcador
    Ttd, Fg = decompose_points(rng, pts, T.fg_lambda)
    out["team_td"], out["team_fg"] = Ttd, Fg

    # ----- QB que juega (primer disponible por prioridad; si ninguno, reemplazo genérico)
    nq = len(qbs)
    if nq:
        qav = rng.random((n, nq)) < qbs["p_active"].to_numpy()[None, :]
        first = np.where(qav.any(axis=1), qav.argmax(axis=1), -1)
    else:
        first = np.full(n, -1)
    qb_pick = first                                       # -1 = reemplazo genérico
    def qpar(col, default):
        arr = np.append(qbs[col].to_numpy(float), default) if nq else np.array([default])
        return arr[qb_pick]                                # índice -1 → último (genérico)
    cmp_q = qpar("cmp_pct", 0.62); ypc_q = qpar("ypc_qb", 10.8)
    int_q = qpar("int_rate", 0.025); sack_q = qpar("sack_rate", 0.07)
    ptd_q = qpar("ptd_rate", 0.04)

    # ----- receptores y corredores disponibles
    P = len(sk)
    avail = (rng.random((n, P)) < sk["p_active"].to_numpy(float)[None, :]) if P else np.zeros((n, 0), bool)
    ts = sk["tgt_share"].to_numpy(float)[None, :] * avail if P else np.zeros((n, 0))
    cs = sk["car_share"].to_numpy(float)[None, :] * avail if P else np.zeros((n, 0))
    # los QB también corren: se añaden como corredores
    q_car = (qbs["car_share"].to_numpy(float) if nq else np.zeros(0))
    q_ypc = (qbs["ypc"].to_numpy(float) if nq else np.zeros(0))
    q_rtd = (qbs["rushtd_rate"].to_numpy(float) if nq else np.zeros(0))
    q_sel = np.zeros((n, nq))
    for j in range(nq):
        q_sel[:, j] = (qb_pick == j)
    cs_all = np.hstack([cs, q_car[None, :] * q_sel]) if nq else cs
    ypc_all = np.concatenate([sk["ypc"].to_numpy(float), q_ypc]) if P or nq else np.zeros(0)
    rtd_all = np.concatenate([sk["rushtd_rate"].to_numpy(float), q_rtd]) if P or nq else np.zeros(0)

    # --- targets (incluye bucket "otros")
    oth_t = max(T.oth_tgt, C["oth_floor"])
    tsum = ts.sum(axis=1) + oth_t
    pt = np.hstack([ts, np.full((n, 1), oth_t)]) / tsum[:, None]
    pt = _dirichlet_rows(rng, pt, C["dm_tgt"])
    n_tgt = np.rint(A * C["tgt_ratio"]).astype(int)
    tg = rng.multinomial(n_tgt, pt)                       # (n, P+1)

    # --- calibración del QB sobre el catch rate del equipo
    catch_i = sk["catch"].to_numpy(float) if P else np.zeros(0)
    exp_catch = (ts * catch_i[None, :]).sum(axis=1) + oth_t * C["oth_catch"]
    exp_catch = exp_catch / tsum
    qbf = np.clip(cmp_q / np.maximum(exp_catch, 0.3), 0.8, 1.2)
    catch_all = np.hstack([np.tile(catch_i, (n, 1)), np.full((n, 1), C["oth_catch"])])
    pc = np.clip(catch_all * qbf[:, None] * (1 + C["eta_catch"] * eta_p[:, None]), 0.15, 0.95)
    rec = rng.binomial(tg, pc)
    ypr_i = np.concatenate([sk["ypr"].to_numpy(float), [C["oth_ypr"]]]) if P else np.array([C["oth_ypr"]])
    exp_ypr = ((rec * ypr_i[None, :]).sum(axis=1) / np.maximum(rec.sum(axis=1), 1))
    qby = np.clip(ypc_q / np.maximum(exp_ypr, 5.0), 0.8, 1.25) if True else 1.0
    qby = np.where(rec.sum(axis=1) > 0, qby, 1.0)
    scale = (ypr_i[None, :] * T.f_pass * qby[:, None] * np.exp(C["eta_ypr"] * eta_p[:, None])) / C["rec_shape"]
    shape = np.maximum(rec * C["rec_shape"], 1e-9)
    ryd = np.where(rec > 0, rng.gamma(shape, 1.0) * scale, 0.0)

    # --- TD aéreos / terrestres
    q_pass = np.clip((A * ptd_q) / np.maximum(A * ptd_q + R * 0.035 * 1.0, 1e-6), 0.35, 0.8)
    ptd = rng.binomial(Ttd, q_pass)
    rtd_tot = Ttd - ptd
    rectd_i = np.concatenate([sk["rectd_rate"].to_numpy(float), [0.03]]) if P else np.array([0.03])
    w_rec = tg * rectd_i[None, :] + 1e-9
    w_rec = w_rec / w_rec.sum(axis=1, keepdims=True)
    rec_td = rng.multinomial(ptd, w_rec)

    # --- acarreos
    oth_c = max(T.oth_car, C["oth_floor"])
    cs_sum = cs_all.sum(axis=1) + oth_c
    pcar = np.hstack([cs_all, np.full((n, 1), oth_c)]) / cs_sum[:, None]
    pcar = _dirichlet_rows(rng, pcar, C["dm_car"])
    cr = rng.multinomial(R, pcar)
    ypc_aug = np.concatenate([ypc_all, [C["oth_ypc"]]])
    shape_r = np.maximum(cr * C["rush_shape"], 1e-9)
    scale_r = (ypc_aug[None, :] * T.f_rush * np.exp(C["eta_ypc"] * eta_r[:, None])) / C["rush_shape"]
    rsy = np.where(cr > 0, rng.gamma(shape_r, 1.0) * scale_r, 0.0)
    rtd_aug = np.concatenate([rtd_all, [0.03]])
    w_r = cr * rtd_aug[None, :] + 1e-9
    w_r = w_r / w_r.sum(axis=1, keepdims=True)
    ru_td = rng.multinomial(rtd_tot, w_r)

    # ----- salidas por jugador
    names = []
    for j in range(P):
        r = sk.iloc[j]
        pid = r["pid"]
        out[f"{pid}|rec"] = rec[:, j]
        out[f"{pid}|tgt"] = tg[:, j]
        out[f"{pid}|rec_yds"] = ryd[:, j]
        out[f"{pid}|rec_td"] = rec_td[:, j]
        out[f"{pid}|rush_att"] = cr[:, j]
        out[f"{pid}|rush_yds"] = rsy[:, j]
        out[f"{pid}|rush_td"] = ru_td[:, j]
        out[f"{pid}|active"] = avail[:, j].astype(np.int8)
    # reparto titular / suplente: el QB principal toma ~94 % de los intentos; el resto, el siguiente QB disponible
    prim_att = rng.binomial(A, C["qb_primary_share"])
    frac = prim_att / np.maximum(A, 1)
    cmp_tot = rec.sum(axis=1)
    cmp_prim = rng.binomial(cmp_tot, frac)
    yds_tot = ryd.sum(axis=1)
    yds_prim = yds_tot * frac
    sec = np.full(n, -2)                                   # índice del QB secundario (-2 = ninguno)
    if nq > 1:
        # siguiente disponible distinto del primario
        qav2 = qav.copy()
        qav2[np.arange(n), np.where(qb_pick >= 0, qb_pick, 0)] = False
        has2 = qav2.any(axis=1) & (qb_pick >= 0)
        sec = np.where(has2, qav2.argmax(axis=1), -2)
    for j in range(nq):
        r = qbs.iloc[j]
        pid = r["pid"]
        sel = (qb_pick == j)
        sel2 = (sec == j)
        out[f"{pid}|active"] = sel.astype(np.int8)
        out[f"{pid}|pass_att"] = np.where(sel, prim_att, np.where(sel2, A - prim_att, 0))
        out[f"{pid}|cmp"] = np.where(sel, cmp_prim, np.where(sel2, cmp_tot - cmp_prim, 0))
        out[f"{pid}|pass_yds"] = np.where(sel, yds_prim, np.where(sel2, yds_tot - yds_prim, 0.0))
        out[f"{pid}|pass_td"] = np.where(sel, rng.binomial(ptd, frac), np.where(sel2, 0, 0))
        out[f"{pid}|int"] = np.where(sel, rng.poisson(prim_att * int_q), 0)
        out[f"{pid}|sacks"] = np.where(sel, rng.poisson(prim_att * sack_q / np.maximum(1 - sack_q, 0.5)), 0)
        k = P + j
        out[f"{pid}|rush_att"] = cr[:, k]
        out[f"{pid}|rush_yds"] = rsy[:, k]
        out[f"{pid}|rush_td"] = ru_td[:, k]
    out["team_pass_yds"] = ryd.sum(axis=1)
    out["team_rush_yds"] = rsy.sum(axis=1)
    return out


def simulate_game(rng: np.random.Generator, n: int, home: TeamInput, away: TeamInput, mu_margin: float, mu_total: float,
                  resid: np.ndarray | None, C: dict | None = None) -> dict:
    m, t, hp, ap = sample_scores(rng, n, mu_margin, mu_total, resid)
    mu_h, mu_a = (mu_total + mu_margin) / 2, (mu_total - mu_margin) / 2
    sd_p = float(np.std(hp)) or 9.5
    h = simulate_team(rng, n, home, hp, (hp - ap).astype(float), mu_h, sd_p, C)
    a = simulate_team(rng, n, away, ap, (ap - hp).astype(float), mu_a, sd_p, C)
    return {"margin": m, "total": t, "home_pts": hp, "away_pts": ap, "home": h, "away": a}
