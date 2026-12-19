"""Descarga de datos públicos de nflverse (gratis) a una caché local en Parquet.

Las temporadas pasadas se descargan una sola vez; la temporada vigente se refresca en cada ejecución.
Cada descarga registra su fecha/hora para mostrar "última actualización" en la app.
"""
from __future__ import annotations
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from . import config

NF = config.CACHE / "nflverse"
NF.mkdir(parents=True, exist_ok=True)
META = NF / "_meta.json"

PBP_COLS = [
    "game_id", "season", "week", "season_type", "posteam", "defteam", "home_team", "away_team", "posteam_type",
    "play_type", "pass", "rush", "qb_dropback", "qb_scramble", "epa", "success", "wp", "score_differential",
    "down", "ydstogo", "yardline_100", "yards_gained", "air_yards", "yards_after_catch", "complete_pass",
    "pass_touchdown", "rush_touchdown", "touchdown", "interception", "fumble_lost", "sack", "qb_hit",
    "first_down", "third_down_converted", "third_down_failed", "fourth_down_converted", "fourth_down_failed",
    "penalty", "penalty_yards", "drive", "fixed_drive", "fixed_drive_result", "game_seconds_remaining", "qtr",
    "no_huddle", "shotgun", "cpoe", "xpass", "pass_oe", "passer_player_id", "passer_player_name",
    "receiver_player_id", "receiver_player_name", "rusher_player_id", "rusher_player_name", "pass_location",
    "pass_length", "run_location", "run_gap", "field_goal_attempt", "field_goal_result", "kick_distance",
    "kicker_player_id", "kicker_player_name", "extra_point_attempt", "two_point_attempt", "special_teams_play",
    "temp", "wind", "roof", "surface", "ep", "was_pressure", "time_to_throw", "number_of_pass_rushers",
    "defenders_in_box", "defense_man_zone_type", "defense_coverage_type", "offense_formation", "xyac_epa",
    "qb_epa", "touchback", "kickoff_attempt", "punt_attempt", "timeout", "spread_line", "total_line",
    "goal_to_go", "play_deleted", "fumble", "desc",
]


def current_season(today: date | None = None) -> int:
    t = today or date.today()
    return t.year if t.month >= 3 else t.year - 1


def _read_meta() -> dict:
    try:
        return json.loads(META.read_text())
    except Exception:
        return {}


def _write_meta(m: dict) -> None:
    META.write_text(json.dumps(m, indent=2, ensure_ascii=False))


def _stamp(name: str, ok: bool, rows: int, err: str | None = None) -> None:
    m = _read_meta()
    m[name] = {"ok": ok, "rows": rows, "error": err, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_meta(m)


def _to_pd(df) -> pd.DataFrame:
    return df.to_pandas() if hasattr(df, "to_pandas") else df


def _fetch(name: str, season: int, nfl) -> pd.DataFrame:
    if name == "schedules":
        return _to_pd(nfl.load_schedules([season]))
    if name == "pbp":
        df = _to_pd(nfl.load_pbp([season]))
        keep = [c for c in PBP_COLS if c in df.columns]
        return df[keep]
    if name == "player_stats":
        return _to_pd(nfl.load_player_stats([season]))
    if name == "injuries":
        return _to_pd(nfl.load_injuries([season]))
    if name == "snap_counts":
        return _to_pd(nfl.load_snap_counts([season]))
    if name == "rosters":
        fn = getattr(nfl, "load_rosters_weekly", None) or nfl.load_rosters
        return _to_pd(fn([season]))
    if name == "ff_opportunity":
        return _to_pd(nfl.load_ff_opportunity([season]))
    if name.startswith("ngs_"):
        return _to_pd(nfl.load_nextgen_stats([season], stat_type=name.split("_", 1)[1]))
    if name == "depth_charts":
        return _to_pd(nfl.load_depth_charts([season]))
    raise ValueError(name)


# dataset -> primera temporada disponible/útil
DATASETS = {
    "schedules": config.FIRST_SEASON - 1,
    "pbp": config.FIRST_SEASON - 1,
    "player_stats": config.FIRST_SEASON - 1,
    "injuries": 2018,
    "snap_counts": 2018,
    "rosters": 2018,
    "ff_opportunity": 2018,
    "ngs_passing": 2018,
    "ngs_receiving": 2018,
    "ngs_rushing": 2018,
    "depth_charts": None,  # solo temporada vigente
}
CRITICAL = {"schedules", "pbp", "player_stats"}


def path_for(name: str, season: int) -> Path:
    return NF / f"{name}_{season}.parquet"


def load(name: str, seasons: list[int] | None = None) -> pd.DataFrame:
    """Lee la caché local de un dataset (concatena temporadas)."""
    files = sorted(NF.glob(f"{name}_*.parquet"))
    if seasons is not None:
        files = [f for f in files if int(f.stem.rsplit("_", 1)[1]) in set(seasons)]
    if not files:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def download_all(force: bool = False, only: list[str] | None = None, verbose: bool = True) -> dict:
    import nflreadpy as nfl

    cur = current_season()
    log: dict[str, str] = {}
    for name, first in DATASETS.items():
        if only and name not in only:
            continue
        seasons = [cur] if first is None else list(range(first, cur + 1))
        total = 0
        try:
            for s in seasons:
                f = path_for(name, s)
                refresh = force or (not f.exists()) or s >= cur
                if not refresh:
                    total += len(pd.read_parquet(f, columns=None)) if False else 0
                    continue
                t0 = time.time()
                try:
                    df = _fetch(name, s, nfl)
                except Exception as e:  # temporada sin datos todavía
                    if s == cur and f.exists():
                        continue
                    if verbose:
                        print(f"  · {name} {s}: no disponible ({type(e).__name__})")
                    continue
                if df is None or len(df) == 0:
                    continue
                for c in df.columns:  # parquet no tolera columnas object mixtas
                    if df[c].dtype == object:
                        df[c] = df[c].astype("string")
                df.to_parquet(f, index=False)
                total += len(df)
                if verbose:
                    print(f"  ✓ {name} {s}: {len(df):,} filas ({time.time() - t0:.1f}s)")
            _stamp(name, True, total)
            log[name] = "ok"
        except Exception as e:
            _stamp(name, False, 0, f"{type(e).__name__}: {e}")
            log[name] = f"ERROR {e}"
            if verbose:
                print(f"  ✗ {name}: {e}", file=sys.stderr)
            if name in CRITICAL:
                raise
    return log


def meta() -> dict:
    return _read_meta()


if __name__ == "__main__":
    print(download_all(force="--force" in sys.argv))
