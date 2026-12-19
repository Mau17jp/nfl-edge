"""Construye las tablas base a partir del play-by-play y el calendario de nflverse.

- `team_games`: una fila por (partido, equipo) con métricas ofensivas (off_*) y defensivas (def_* = lo que permitió).
- `game_context`: una fila por partido con contexto (descanso, clima, estadio, viaje, QB titulares, momios de cierre).
- Garbage time = wp < 5 % o > 95 %. Las métricas de eficiencia lo excluyen; los conteos (jugadas, puntos) no.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import teams as T


def clean_schedule(sched: pd.DataFrame) -> pd.DataFrame:
    s = sched.copy()
    for c in ("home_team", "away_team"):
        s[c] = s[c].map(T.norm)
    s["gameday"] = pd.to_datetime(s["gameday"])
    s["played"] = s["home_score"].notna() & s["away_score"].notna()
    s["margin"] = s["home_score"] - s["away_score"]
    s["game_total"] = s["home_score"] + s["away_score"]
    s["gidx"] = s["season"] * 30 + s["week"]          # índice temporal monótono
    return s.sort_values(["gameday", "gametime", "game_id"]).reset_index(drop=True)


# ----------------------------------------------------------------------------- play by play
def _prep_pbp(pbp: pd.DataFrame) -> pd.DataFrame:
    p = pbp.copy()
    p["posteam"] = p["posteam"].map(lambda x: T.norm(x) if isinstance(x, str) else x)
    p["defteam"] = p["defteam"].map(lambda x: T.norm(x) if isinstance(x, str) else x)
    p = p[p["season_type"].isin(["REG", "POST"])]
    p = p[p["posteam"].notna() & p["defteam"].notna()]
    p = p[p["play_type"].isin(["pass", "run"]) & p["epa"].notna()]
    p = p[p["play_deleted"].fillna(0) == 0] if "play_deleted" in p else p
    p["dropback"] = (p["qb_dropback"].fillna(0) == 1)
    p["designed_rush"] = (p["rush"].fillna(0) == 1) & ~p["dropback"]
    p["garbage"] = (p["wp"] < 0.05) | (p["wp"] > 0.95)
    p["explosive"] = np.where(p["dropback"], (p["yards_gained"] >= 20), (p["yards_gained"] >= 10)).astype(float)
    p["early_down"] = p["down"].isin([1, 2])
    return p


def build_team_games(pbp: pd.DataFrame, sched: pd.DataFrame) -> pd.DataFrame:
    p = _prep_pbp(pbp)
    ng = p[~p["garbage"]]

    def agg(df: pd.DataFrame) -> pd.DataFrame:
        g = df.groupby(["game_id", "posteam"])
        out = pd.DataFrame({
            "n_db": g["dropback"].sum(),
            "n_rush": g["designed_rush"].sum(),
            "n_plays": g.size(),
            "epa_play": g["epa"].mean(),
            "sr": g["success"].mean(),
            "explosive": g["explosive"].mean(),
            "proe": g["pass_oe"].mean(),
            "xpass": g["xpass"].mean(),
        })
        d = df[df["dropback"]].groupby(["game_id", "posteam"])
        out["epa_pass"] = d["epa"].mean()
        out["sr_pass"] = d["success"].mean()
        out["sack_rate"] = d["sack"].mean()
        out["cpoe"] = d["cpoe"].mean()
        out["pressure_rate"] = d["was_pressure"].mean() if "was_pressure" in df else np.nan
        out["adot"] = d["air_yards"].mean()
        r = df[df["designed_rush"]].groupby(["game_id", "posteam"])
        out["epa_rush"] = r["epa"].mean()
        out["sr_rush"] = r["success"].mean()
        ed = df[df["early_down"]].groupby(["game_id", "posteam"])
        out["epa_early"] = ed["epa"].mean()
        return out

    a = agg(ng).add_prefix("ng_")                      # sin garbage time
    # conteos totales (incluye garbage time)
    gall = p.groupby(["game_id", "posteam"])
    allc = pd.DataFrame({
        "tot_plays": gall.size(),
        "tot_db": gall["dropback"].sum(),
        "tot_yards": gall["yards_gained"].sum(),
        "tot_epa": gall["epa"].sum(),
        "turnovers": gall["interception"].sum() + gall["fumble_lost"].sum(),
        "sacks_taken": gall["sack"].sum(),
        "qb_hits": gall["qb_hit"].sum(),
        "third_conv": gall["third_down_converted"].sum(),
        "third_fail": gall["third_down_failed"].sum(),
        "fourth_conv": gall["fourth_down_converted"].sum(),
        "fourth_fail": gall["fourth_down_failed"].sum(),
        "penalties": gall["penalty"].sum(),
        "penalty_yards": gall["penalty_yards"].sum(),
        "pass_yards": p[p["dropback"]].groupby(["game_id", "posteam"])["yards_gained"].sum(),
        "rush_yards": p[p["designed_rush"]].groupby(["game_id", "posteam"])["yards_gained"].sum(),
    })
    rz = p[p["yardline_100"] <= 20].groupby(["game_id", "posteam"])
    allc["rz_plays"] = rz.size()
    allc["rz_td"] = rz["touchdown"].sum() if "touchdown" in p else np.nan
    allc["rz_epa"] = rz["epa"].mean()
    # drives en zona roja = aproximación por jugadas
    off = a.join(allc, how="outer").reset_index().rename(columns={"posteam": "team"})
    off["third_rate"] = off["third_conv"] / (off["third_conv"] + off["third_fail"]).replace(0, np.nan)
    off["ypp"] = off["tot_yards"] / off["tot_plays"]
    off["n_rush_tot"] = off["tot_plays"] - off["tot_db"]
    off["ypdb"] = off["pass_yards"] / off["tot_db"].replace(0, np.nan)      # yardas netas por dropback
    off["ypc"] = off["rush_yards"] / off["n_rush_tot"].replace(0, np.nan)
    off["pass_rate_raw"] = off["tot_db"] / off["tot_plays"]

    # Equipos especiales: EPA de patadas (FG, kickoffs, punts) por partido, atribuido al equipo que patea
    st = pbp[pbp["season_type"].isin(["REG", "POST"])].copy()
    st = st[(st["field_goal_attempt"] == 1) | (st["punt_attempt"] == 1) | (st["kickoff_attempt"] == 1)]
    st = st[st["epa"].notna() & st["posteam"].notna()]
    st["posteam"] = st["posteam"].map(T.norm)
    st_epa = st.groupby(["game_id", "posteam"])["epa"].sum().rename("st_epa").reset_index().rename(columns={"posteam": "team"})
    off = off.merge(st_epa, on=["game_id", "team"], how="left")

    # unir con el calendario
    s = clean_schedule(sched)
    base = s[["game_id", "season", "week", "gameday", "gidx", "home_team", "away_team", "home_score", "away_score",
              "game_type", "played"]]
    h = base.rename(columns={"home_team": "team", "away_team": "opp", "home_score": "pts_for", "away_score": "pts_against"}).assign(home=1)
    v = base.rename(columns={"away_team": "team", "home_team": "opp", "away_score": "pts_for", "home_score": "pts_against"}).assign(home=0)
    tg = pd.concat([h, v], ignore_index=True)
    tg = tg.merge(off, on=["game_id", "team"], how="left")
    tg = tg[tg["played"] & tg["ng_n_plays"].notna()].copy()

    # métricas defensivas = ofensiva del rival en el mismo partido
    mcols = [c for c in off.columns if c not in ("game_id", "team")]
    opp = tg[["game_id", "team"] + mcols].rename(columns={"team": "opp", **{c: f"def_{c}" for c in mcols}})
    tg = tg.merge(opp, on=["game_id", "opp"], how="left")
    tg = tg.rename(columns={c: f"off_{c}" for c in mcols})
    tg["margin"] = tg["pts_for"] - tg["pts_against"]
    return tg.sort_values(["gidx", "game_id", "home"], ascending=[True, True, False]).reset_index(drop=True)


# ----------------------------------------------------------------------------- contexto de partido
def build_game_context(sched: pd.DataFrame) -> pd.DataFrame:
    s = clean_schedule(sched)
    s["stadium"] = s["stadium"].astype("string").fillna("")
    is_neutral = (s["location"].astype("string") == "Neutral").fillna(False).astype(bool)
    s["neutral_loc"] = is_neutral
    venues = [T.venue_info(h, st, bool(n)) for h, st, n in zip(s["home_team"], s["stadium"], is_neutral)]
    s["venue_lat"] = [v["lat"] for v in venues]
    s["venue_lon"] = [v["lon"] for v in venues]
    s["venue_tz"] = [v["tz"] for v in venues]
    s["alt_ft"] = [v["alt_ft"] for v in venues]
    s["venue_mapped"] = [v["mapped"] for v in venues]
    s["neutral"] = is_neutral
    s["home_travel_km"] = [T.travel_km(t, v) for t, v in zip(s["home_team"], venues)]
    s["away_travel_km"] = [T.travel_km(t, v) for t, v in zip(s["away_team"], venues)]
    s["home_tz_shift"] = [T.tz_shift_hours(t, v) for t, v in zip(s["home_team"], venues)]
    s["away_tz_shift"] = [T.tz_shift_hours(t, v) for t, v in zip(s["away_team"], venues)]
    roof = s["roof"].astype("string").fillna("outdoors").str.lower()
    known = s["roof"].notna()
    s["roof_closed"] = roof.isin(["dome", "closed"]).astype(float).where(known)   # techo cerrado/domo (0-1)
    # Partidos futuros sin dato de techo: probabilidad = fracción de cierres en los últimos 10 partidos del local
    for i in s.index[~known]:
        prev = s[(s["home_team"] == s.at[i, "home_team"]) & known & (~s["neutral_loc"]) & (s["gameday"] < s.at[i, "gameday"])]
        s.at[i, "roof_closed"] = float(prev["roof_closed"].tail(10).mean()) if len(prev) else 0.0
    s["roof_uncertain"] = ((s["roof_closed"] > 0.15) & (s["roof_closed"] < 0.85)).astype(int)
    s["roof_known"] = known
    s["surface_turf"] = (~s["surface"].astype("string").fillna("grass").str.lower().isin(["grass", "dirt"])).astype(int)
    s["primetime"] = s["gametime"].astype("string").fillna("13:00").str[:2].astype(int).ge(19).astype(int)
    s["is_thu"] = (s["weekday"] == "Thursday").astype(int)
    s["is_mon"] = (s["weekday"] == "Monday").astype(int)
    s["short_week_home"] = (s["home_rest"].fillna(7) <= 5).astype(int)
    s["short_week_away"] = (s["away_rest"].fillna(7) <= 5).astype(int)
    s["bye_home"] = (s["home_rest"].fillna(7) >= 13).astype(int)
    s["bye_away"] = (s["away_rest"].fillna(7) >= 13).astype(int)
    s["rest_diff"] = s["home_rest"].fillna(7).clip(upper=14) - s["away_rest"].fillna(7).clip(upper=14)
    # momios de cierre → probabilidad sin margen (si hay)
    from .odds_math import american_to_decimal, two_way_no_vig
    def nv(a, b):
        if pd.isna(a) or pd.isna(b):
            return np.nan
        try:
            return two_way_no_vig(american_to_decimal(a), american_to_decimal(b), "power")[0]
        except Exception:
            return np.nan
    s["p_home_mkt"] = [nv(h, a) for h, a in zip(s["home_moneyline"], s["away_moneyline"])]
    return s
