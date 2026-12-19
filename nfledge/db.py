"""Base de datos SQLite (data/zona_edge.sqlite): copia consultable de todo lo que produce el pipeline.

La fuente de verdad del historial de predicciones es `ledger/predictions.csv` (solo se añade); esta base se reconstruye
y sirve para consultas propias (por ejemplo con DB Browser for SQLite o Excel/Power Query).
"""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path

from . import config as CFG
from .export_web import clean

DB_FILE = CFG.DATA / "zona_edge.sqlite"
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, generated_utc TEXT, model_version TEXT, n_sims INTEGER, notes TEXT);
CREATE TABLE IF NOT EXISTS game_predictions (
  run_id TEXT, game_id TEXT, season INTEGER, week INTEGER, home TEXT, away TEXT, kickoff_utc TEXT, status TEXT,
  mu_margin REAL, mu_total REAL, p_home REAL, p_home_market REAL, spread_home REAL, total_line REAL, confidence REAL,
  PRIMARY KEY (run_id, game_id));
CREATE TABLE IF NOT EXISTS picks (
  run_id TEXT, game_id TEXT, market TEXT, selection TEXT, player TEXT, stat TEXT, side TEXT, line REAL, odds_american REAL,
  odds_decimal REAL, p_model REAL, p_push REAL, p_market_novig REAL, edge REAL, ev REAL, confidence REAL, tier TEXT, book TEXT);
CREATE TABLE IF NOT EXISTS player_projections (
  run_id TEXT, game_id TEXT, pid TEXT, name TEXT, team TEXT, pos TEXT, p_active REAL, stat TEXT, mean REAL, sd REAL, confidence REAL);
CREATE INDEX IF NOT EXISTS ix_pp_game ON player_projections (run_id, game_id);
"""


def save_run(res: dict, meta: dict, path: Path | None = None) -> Path:
    path = path or DB_FILE
    res = {"weeks": clean(res["weeks"]), "picks": clean(res["picks"])}      # tipos nativos (sqlite no acepta Timestamp/numpy)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    run_id = meta["generated_utc"]
    con.execute("DELETE FROM runs WHERE run_id=?", (run_id,))
    con.execute("INSERT INTO runs VALUES (?,?,?,?,?)", (run_id, meta["generated_utc"], meta["model_version"], meta["n_sims"], json.dumps(meta.get("notas_datos", []), ensure_ascii=False)))
    for w in res["weeks"]:
        for G in w["games"]:
            m, mk = G["model"], G["market"]
            con.execute("INSERT OR REPLACE INTO game_predictions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (run_id, G["id"], G["season"], G["week"], G["home"], G["away"], G["kickoff_utc"], G["status"], m["mu_margin"], m["mu_total"],
                         m["p_home"], mk["p_home_novig"], mk["spread_home"], mk["total"], G["confidence"]["score"]))
            for p in G["players"]:
                for stat, d in p["dists"].items():
                    con.execute("INSERT INTO player_projections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                (run_id, G["id"], p["pid"], p["name"], p["team"], p["pos"], p["p_active"], stat, d["mean"], d["sd"], p["conf"][stat]["score"]))
    for pk in res["picks"]:
        con.execute("INSERT INTO picks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (run_id, pk["game_id"], pk["market"], pk.get("selection"), pk.get("player"), pk.get("stat"), pk.get("side"), pk.get("line"),
                     pk.get("odds_american"), pk.get("odds_dec"), pk["p_model"], pk.get("p_push"), pk.get("p_market_novig"), pk["edge"], pk["ev"],
                     pk["confidence"], pk["tier"], pk.get("book")))
    con.commit()
    con.close()
    return path
