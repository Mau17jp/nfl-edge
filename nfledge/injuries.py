"""Disponibilidad de jugadores a partir del injury report oficial (nflverse) — probabilidades EMPÍRICAS.

P(juega | designación oficial, estado de práctica) se estima con todos los reportes 2018+ cruzados con los snaps
reales de ese partido. Nada de porcentajes inventados: si hay pocos casos, se usa el nivel más general.
"""
from __future__ import annotations
import json
import numpy as np
import pandas as pd

from . import config, teams as T
from . import data_download as dd

TABLE_FILE = config.MODELS / "availability_table.json"


def _practice_cat(x) -> str:
    if not isinstance(x, str) or not x:
        return "none"
    x = x.lower()
    if "full" in x:
        return "full"
    if "limited" in x:
        return "limited"
    if "did not" in x or "dnp" in x:
        return "dnp"
    return "none"


def _status_cat(x) -> str:
    return x if isinstance(x, str) and x in ("Out", "Doubtful", "Questionable") else "none"


def build_availability_table(min_n: int = 25) -> dict:
    inj = dd.load("injuries")
    snaps = dd.load("snap_counts")
    ros = dd.load("rosters")
    if inj.empty or snaps.empty or ros.empty:
        return {}
    m = ros[["gsis_id", "pfr_id"]].dropna().drop_duplicates("gsis_id")
    inj = inj[inj["game_type"].eq("REG")].merge(m, on="gsis_id", how="left")
    s = snaps[snaps["game_type"].eq("REG")].copy()
    s["played"] = (s["offense_snaps"].fillna(0) + s["defense_snaps"].fillna(0) + s["st_snaps"].fillna(0)) > 0
    s = s[["season", "week", "pfr_player_id", "played"]].drop_duplicates(["season", "week", "pfr_player_id"])
    d = inj.merge(s, left_on=["season", "week", "pfr_id"], right_on=["season", "week", "pfr_player_id"], how="left")
    d = d[d["pfr_id"].notna()].copy()                 # solo jugadores con mapeo de ID verificable
    d["played"] = d["played"].fillna(False).astype(bool)   # sin fila de snaps = no jugó
    d["status"] = d["report_status"].map(_status_cat)
    d["practice"] = d["practice_status"].map(_practice_cat)
    d["pos_grp"] = d["position"].map(lambda p: "QB" if p == "QB" else "SKILL" if p in ("RB", "WR", "TE", "FB") else "OTHER")
    tab: dict = {}
    for keys in (["status", "practice", "pos_grp"], ["status", "practice"], ["status"]):
        g = d.groupby(keys)["played"].agg(["mean", "count"])
        for k, r in g.iterrows():
            k = k if isinstance(k, tuple) else (k,)
            if r["count"] >= min_n:
                tab["|".join(k)] = {"p": float(r["mean"]), "n": int(r["count"])}
    TABLE_FILE.write_text(json.dumps(tab, indent=1, ensure_ascii=False))
    return tab


def load_table() -> dict:
    if TABLE_FILE.exists():
        return json.loads(TABLE_FILE.read_text())
    return build_availability_table()


def p_active(status, practice, pos, table: dict) -> tuple[float, str]:
    """Probabilidad de jugar y la fuente (nivel de detalle usado)."""
    s, pr = _status_cat(status), _practice_cat(practice)
    grp = "QB" if pos == "QB" else "SKILL" if pos in ("RB", "WR", "TE", "FB") else "OTHER"
    if s == "Out":
        return 0.0, "oficial: Out"
    for key in (f"{s}|{pr}|{grp}", f"{s}|{pr}", s):
        if key in table:
            return table[key]["p"], f"empírico ({key}, n={table[key]['n']})"
    return (0.05 if s == "Doubtful" else 0.55 if s == "Questionable" else 0.97), "supuesto (sin muestra suficiente)"


def latest_report(season: int, week: int) -> pd.DataFrame:
    inj = dd.load("injuries", [season])
    if inj.empty:
        return inj
    r = inj[(inj["week"] == week) & inj["game_type"].eq("REG")].copy() if "game_type" in inj else inj[inj["week"] == week].copy()
    r["team"] = r["team"].map(T.norm)
    return r


# ----------------------------------------------------------------------------- jugadores SIN reporte de lesión
def role_bin(avg_tgt: float, avg_car: float, pos: str) -> str:
    if pos == "QB":
        return "qb"
    v = (avg_tgt or 0) + (avg_car or 0)
    return "high" if v >= 6 else "mid" if v >= 2 else "low"


def build_unreported_table(pg_feat: pd.DataFrame, cand_feat: pd.DataFrame, min_n: int = 40) -> dict:
    """P(juega | candidato reciente SIN reporte de lesión, rol) medida con snaps reales (nflverse snap_counts)."""
    snaps = dd.load("snap_counts")
    ros = dd.load("rosters")
    inj = dd.load("injuries")
    if snaps.empty or ros.empty or cand_feat.empty:
        return {}
    m = ros[["gsis_id", "pfr_id"]].dropna().drop_duplicates("gsis_id")
    s = snaps[snaps["game_type"].eq("REG")].copy()
    s["played"] = s["offense_snaps"].fillna(0) > 0
    s = s.merge(m, left_on="pfr_player_id", right_on="pfr_id", how="inner")
    s = s[["season", "week", "team", "gsis_id", "played"]].drop_duplicates(["season", "week", "gsis_id"])
    s["team"] = s["team"].map(T.norm)
    played_set = set(zip(s["season"], s["week"], s["gsis_id"]))
    team_games = s.groupby(["season", "week", "team"]).size().reset_index()[["season", "week", "team"]]
    # reportados (cualquier designación) por semana
    rep_set = set()
    if len(inj):
        r = inj[inj["game_type"].eq("REG")]
        rep_set = set(zip(r["season"], r["week"], r["gsis_id"]))
    c = cand_feat.copy()
    c["season"] = c["gidx"] // 30
    c["week"] = c["gidx"] % 30
    c = c[c["season"] >= 2018]
    c = c[[(sw[0], sw[1], p) not in rep_set for sw, p in zip(zip(c["season"], c["week"]), c["pid"])]]
    pm = m.set_index("gsis_id")["pfr_id"]
    c = c[c["pid"].isin(pm.index)]
    # solo jugadores en la lista ACTIVA esa semana (excluye Injured Reserve, practice squad, etc.)
    act = ros[ros["status"].eq("ACT")]
    act_set = set(zip(act["season"], act["week"], act["gsis_id"]))
    c = c[[(a, b, p) in act_set for a, b, p in zip(c["season"], c["week"], c["pid"])]]
    # el equipo debe tener datos de snaps ese partido (evita semanas de bye / datos faltantes)
    tg = set(zip(team_games["season"], team_games["week"], team_games["team"]))
    c = c[[(a, b, t) in tg for a, b, t in zip(c["season"], c["week"], c["team"])]]
    c["played"] = [(a, b, p) in played_set for a, b, p in zip(c["season"], c["week"], c["pid"])]
    c["bin"] = [role_bin(a, b, pos) for a, b, pos in zip(c["avg_tgt"], c["avg_car"], c["pos"])]
    c["grp"] = np.where(c["pos"] == "QB", "QB", "SKILL")
    tab = {}
    for keys in (["grp", "bin"], ["grp"]):
        for k, r in c.groupby(keys)["played"].agg(["mean", "count"]).iterrows():
            k = k if isinstance(k, tuple) else (k,)
            if r["count"] >= min_n:
                tab["unreported|" + "|".join(k)] = {"p": float(r["mean"]), "n": int(r["count"])}
    return tab


def p_unreported(pos: str, avg_tgt: float, avg_car: float, table: dict) -> tuple[float, str]:
    grp = "QB" if pos == "QB" else "SKILL"
    b = role_bin(avg_tgt, avg_car, pos)
    for key in (f"unreported|{grp}|{b}", f"unreported|{grp}"):
        if key in table:
            return table[key]["p"], f"empírico sin reporte ({key.split('|',1)[1]}, n={table[key]['n']})"
    return 0.95, "supuesto (sin muestra)"
