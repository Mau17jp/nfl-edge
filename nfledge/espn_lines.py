"""Líneas de props de DraftKings publicadas por el feed público de ESPN (gratis, sin clave).

* Solo trae la **línea** (actual y de apertura), no los momios: esos los escribe el usuario en la app.
* Es un feed **no oficial ni documentado**: puede cambiar o dejar de funcionar. Si falla, se conservan las últimas líneas
  guardadas y la app sigue funcionando.
"""
from __future__ import annotations
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import config as CFG

BOOK = "DraftKings"
BASE = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{ev}/competitions/{ev}/odds/100/propBets"
CACHE_FILE = CFG.DATA / "cache" / "espn_lines.json"

# Solo totales de partido completo (se excluyen "1st Half", "Milestones", anotadores, etc.)
TYPES = {
    "Total Passing Yards": "pass_yds", "Total Passing Attempts": "pass_att", "Total Pass Completions": "cmp",
    "Total Passing Touchdowns": "pass_td", "Total Passing Interceptions": "int", "Total Rushing Yards": "rush_yds",
    "Total Carries": "rush_att", "Total Receptions": "rec", "Total Receiving Yards": "rec_yds",
}


def parse_items(items: list[dict], id_map: dict[str, str], which: str = "current") -> tuple[dict, set]:
    """items del feed → ({pid: {stat: {line, open, updated, book}}}, ids de ESPN sin jugador conocido)."""
    out: dict[str, dict] = {}
    unknown: set[str] = set()
    for it in items:
        name = str((it.get("type") or {}).get("name", "")).replace(" (incl. overtime)", "").strip()
        stat = TYPES.get(name)
        line = ((it.get(which) or {}).get("target") or {}).get("value")
        m = re.search(r"/athletes/(\d+)", str((it.get("athlete") or {}).get("$ref", "")))
        if stat is None or line is None or m is None:
            continue
        pid = id_map.get(m.group(1))
        if pid is None:
            unknown.add(m.group(1))
            continue
        new = {"line": float(line), "open": ((it.get("open") or {}).get("target") or {}).get("value"),
               "updated": it.get("lastUpdated"), "book": BOOK}
        old = out.setdefault(pid, {}).get(stat)
        if old is None or str(new["updated"]) > str(old["updated"]):
            out[pid][stat] = new
    return out, unknown


def fetch_event(event_id: str, session=None, timeout: int = 25) -> list[dict]:
    s = session or requests
    items, page, pages = [], 1, 1
    while page <= pages and page <= 8:
        r = s.get(BASE.format(ev=event_id), params={"limit": 1000, "page": page}, timeout=timeout)
        if r.status_code == 404:          # todavía no hay líneas publicadas para este partido
            return []
        r.raise_for_status()
        d = r.json()
        items += d.get("items", [])
        pages = int(d.get("pageCount", 1) or 1)
        page += 1
    return items


def _read_cache(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def get_lines(games: dict[str, str], id_map: dict[str, str], offline: bool = False, session=None,
              cache_file: Path | None = None) -> tuple[dict, list[str]]:
    """games = {game_id de nflverse: id de evento de ESPN}. Devuelve ({game_id: {pid: {stat: ...}}}, notas)."""
    cache_file = cache_file or CACHE_FILE
    cache = _read_cache(cache_file)
    out, notes, unknown, failed = {}, [], set(), 0
    for gid, ev in games.items():
        lines = None
        if not offline and failed < 3:    # si el feed está caído no insistimos partido por partido
            try:
                lines, unk = parse_items(fetch_event(ev, session), id_map)
                unknown |= unk
            except Exception as e:
                failed += 1
                notes.append(f"Líneas ESPN {gid}: {type(e).__name__}")
        if lines:
            cache[gid] = {"fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"), "players": lines}
        if gid in cache:                  # sin respuesta: se usan las últimas guardadas (llevan su propia fecha)
            out[gid] = cache[gid]["players"]
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(cache))
    n = sum(len(s) for g in out.values() for s in g.values())
    notes.insert(0, f"Líneas de {BOOK} vía ESPN: {n} líneas de jugadores en {len(out)} partido(s)."
                 + (f" {len(unknown)} jugador(es) del feed sin identificar." if unknown else ""))
    return out, notes


def merge_manual(lines: dict, manual_rows: list[dict], players_by_game: dict[str, list[dict]]) -> dict:
    """Las líneas escritas en data/manual_odds.csv sustituyen a las del feed (p. ej. las de tu casa)."""
    from .odds_fetch import norm_name
    for r in manual_rows:
        for p in players_by_game.get(r["game_id"], []):
            if norm_name(p["name"]) == r["norm"]:
                lines.setdefault(r["game_id"], {}).setdefault(p["pid"], {})[r["stat"]] = {
                    "line": r["line"], "open": None, "updated": r["updated"], "book": "Tu archivo"}
    return lines
