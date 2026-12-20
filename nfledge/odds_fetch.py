"""Líneas de mercado: The Odds API (opcional, con clave) + archivo manual (CSV).

* La clave se lee SOLO de la variable de entorno ODDS_API_KEY (en GitHub: Secrets). Nunca se escribe en archivos.
* Cada llamada consume créditos (mercados × regiones). Hay un guardián de presupuesto mensual (ODDS_MONTHLY_BUDGET) y
  un tope por ejecución. Si se agota, se usa la última línea guardada y se avisa; nunca se falla en silencio.
* Disponibilidad de props en el plan gratuito: NO verificada. Si la API devuelve error para props, se registra el mensaje
  y la app sigue funcionando con líneas escritas a mano.
"""
from __future__ import annotations
import csv
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import config as CFG
from . import teams as T
from . import odds_math as OM

BASE = "https://api.the-odds-api.com/v4"
SPORT = "americanfootball_nfl"
PROP_MARKETS = {
    "player_pass_yds": "pass_yds", "player_pass_tds": "pass_td", "player_pass_attempts": "pass_att",
    "player_pass_completions": "cmp", "player_pass_interceptions": "int", "player_rush_yds": "rush_yds",
    "player_rush_attempts": "rush_att", "player_receptions": "rec", "player_reception_yds": "rec_yds",
    "player_anytime_td": "any_td",
}
DEFAULT_PROP_MARKETS = ["player_pass_yds", "player_rush_yds", "player_receptions", "player_reception_yds", "player_anytime_td"]
USAGE_FILE = CFG.LEDGER / "odds_usage.json"
RUN_BUDGET = 150


# ----------------------------------------------------------------------------- nombres
def team_full_names() -> dict[str, str]:
    """'Kansas City Chiefs' -> 'KC'. (LA/LAC comparten ciudad: se corrige con nombres explícitos.)"""
    m = {f"{v[1]} {v[0]}".lower(): k for k, v in T.TEAMS.items()}
    m.update({"los angeles rams": "LA", "los angeles chargers": "LAC", "new york giants": "NYG", "new york jets": "NYJ",
              "washington commanders": "WAS", "las vegas raiders": "LV"})
    return m


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


# ----------------------------------------------------------------------------- presupuesto
def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def read_usage() -> dict:
    if USAGE_FILE.exists():
        try:
            return json.loads(USAGE_FILE.read_text())
        except Exception:
            return {}
    return {}


def write_usage(u: dict) -> None:
    USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
    USAGE_FILE.write_text(json.dumps(u, indent=1))


class Budget:
    def __init__(self, monthly: int | None = None, run_cap: int = RUN_BUDGET):
        self.monthly = monthly if monthly is not None else CFG.ODDS_MONTHLY_BUDGET
        self.run_cap = run_cap
        self.usage = read_usage()
        self.month = _month()
        self.usage.setdefault(self.month, {"used": 0, "calls": 0})
        self.run_used = 0

    def can_spend(self, cost: int) -> bool:
        return (self.usage[self.month]["used"] + cost <= self.monthly) and (self.run_used + cost <= self.run_cap)

    def spend(self, cost: int, headers: dict | None = None) -> None:
        self.usage[self.month]["used"] += cost
        self.usage[self.month]["calls"] += 1
        self.run_used += cost
        if headers:
            for k in ("x-requests-remaining", "x-requests-used"):
                if k in headers:
                    self.usage[self.month][k] = headers[k]
        write_usage(self.usage)


# ----------------------------------------------------------------------------- llamadas
def _get(path: str, params: dict, session=None, timeout: int = 25):
    s = session or requests
    r = s.get(f"{BASE}{path}", params=params, timeout=timeout)
    return r


def fetch_events(session=None) -> tuple[list[dict], list[str]]:
    """Lista de partidos con su id de evento. Este endpoint NO consume créditos."""
    if not CFG.ODDS_API_KEY:
        return [], ["Sin ODDS_API_KEY: se usan las líneas de consenso de nflverse y las manuales."]
    r = _get(f"/sports/{SPORT}/events", {"apiKey": CFG.ODDS_API_KEY, "dateFormat": "iso"}, session)
    if r.status_code != 200:
        return [], [f"The Odds API respondió {r.status_code}: {r.text[:120]}"]
    return r.json(), []


def props_due(budget: "Budget", game_id: str, commence_iso: str, now: datetime | None = None,
              window_h: float = 36.0, min_gap_h: float = 20.0) -> bool:
    """Política para ahorrar créditos: pedir props solo si el partido empieza en <= window_h horas y no se pidieron hace < min_gap_h."""
    now = now or datetime.now(timezone.utc)
    ko = datetime.fromisoformat(commence_iso.replace("Z", "+00:00"))
    if not (0 <= (ko - now).total_seconds() / 3600 <= window_h):
        return False
    last = budget.usage.get("props_fetched", {}).get(game_id)
    if last and (now - datetime.fromisoformat(last)).total_seconds() / 3600 < min_gap_h:
        return False
    return True


PROPS_CACHE = CFG.LEDGER / "props_cache.json"


def load_props_cache(max_age_h: float = 60.0, now: datetime | None = None) -> list[dict]:
    """Líneas de props pedidas en ejecuciones anteriores (cada ejecución solo pide los partidos 'due')."""
    now = now or datetime.now(timezone.utc)
    if not PROPS_CACHE.exists():
        return []
    try:
        c = json.loads(PROPS_CACHE.read_text())
    except Exception:
        return []
    rows = []
    for gid, v in c.items():
        age = (now - datetime.fromisoformat(v["fetched"])).total_seconds() / 3600
        if age <= max_age_h:
            rows += v["rows"]
    return rows


def save_props_cache(game_id: str, rows: list[dict], now: datetime | None = None) -> None:
    c = {}
    if PROPS_CACHE.exists():
        try:
            c = json.loads(PROPS_CACHE.read_text())
        except Exception:
            c = {}
    c[game_id] = {"fetched": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"), "rows": rows}
    PROPS_CACHE.parent.mkdir(parents=True, exist_ok=True)
    PROPS_CACHE.write_text(json.dumps(c))


def mark_props_fetched(budget: "Budget", game_id: str, now: datetime | None = None) -> None:
    budget.usage.setdefault("props_fetched", {})[game_id] = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    write_usage(budget.usage)


def fetch_game_lines(budget: Budget, session=None, regions: str = "us") -> tuple[list[dict], list[str]]:
    """Moneyline / spread / total de todos los partidos con 1 llamada (coste = 3 mercados × regiones)."""
    notes: list[str] = []
    if not CFG.ODDS_API_KEY:
        return [], ["Sin ODDS_API_KEY: se usan las líneas de consenso de nflverse (cierre/actuales) y las manuales."]
    cost = 3 * len(regions.split(","))
    if not budget.can_spend(cost):
        return [], [f"Presupuesto de créditos agotado (usados {budget.usage[budget.month]['used']}/{budget.monthly}); no se consultó The Odds API."]
    p = {"apiKey": CFG.ODDS_API_KEY, "regions": regions, "markets": "h2h,spreads,totals", "oddsFormat": "american", "dateFormat": "iso"}
    if CFG.ODDS_BOOKMAKERS:
        p["bookmakers"] = ",".join(CFG.ODDS_BOOKMAKERS)
        p.pop("regions")
    r = _get(f"/sports/{SPORT}/odds", p, session)
    if r.status_code != 200:
        return [], [f"The Odds API respondió {r.status_code}: {r.text[:120]}"]
    budget.spend(cost, r.headers)
    return r.json(), notes


def fetch_event_props(event_id: str, markets: list[str], budget: Budget, session=None, regions: str = "us") -> tuple[dict | None, str | None]:
    cost = len(markets) * len(regions.split(","))
    if not CFG.ODDS_API_KEY:
        return None, "sin clave"
    if not budget.can_spend(cost):
        return None, "presupuesto agotado"
    p = {"apiKey": CFG.ODDS_API_KEY, "regions": regions, "markets": ",".join(markets), "oddsFormat": "american", "dateFormat": "iso"}
    if CFG.ODDS_BOOKMAKERS:
        p["bookmakers"] = ",".join(CFG.ODDS_BOOKMAKERS)
        p.pop("regions")
    r = _get(f"/sports/{SPORT}/events/{event_id}/odds", p, session)
    if r.status_code != 200:
        return None, f"{r.status_code}: {r.text[:120]}"
    budget.spend(cost, r.headers)
    return r.json(), None


# ----------------------------------------------------------------------------- normalización
def match_event(ev: dict, games: list[dict]) -> str | None:
    names = team_full_names()
    h, a = names.get(ev["home_team"].lower()), names.get(ev["away_team"].lower())
    for g in games:
        if g["home_team"] == h and g["away_team"] == a:
            return g["game_id"]
    return None


def normalize_game_lines(events: list[dict], games: list[dict]) -> list[dict]:
    """Una fila por (partido, casa, mercado, lado) con línea y cuota. Sin normalizar (sin quitar vig)."""
    out = []
    for ev in events:
        gid = match_event(ev, games)
        if not gid:
            continue
        for bk in ev.get("bookmakers", []):
            for mk in bk.get("markets", []):
                for o in mk.get("outcomes", []):
                    name = o["name"]
                    side = {"Over": "over", "Under": "under"}.get(name)
                    if mk["key"] in ("spreads", "h2h"):
                        side = "home" if T.norm(team_full_names().get(name.lower(), "")) == next(g["home_team"] for g in games if g["game_id"] == gid) else "away"
                    out.append({"game_id": gid, "event_id": ev["id"], "book": bk["key"], "market": {"h2h": "moneyline", "spreads": "spread", "totals": "total"}[mk["key"]],
                                "side": side, "line": o.get("point"), "odds": o["price"], "updated": mk.get("last_update") or bk.get("last_update")})
    return out


def normalize_props(ev_odds: dict, game_id: str) -> list[dict]:
    out = []
    for bk in ev_odds.get("bookmakers", []):
        for mk in bk.get("markets", []):
            stat = PROP_MARKETS.get(mk["key"])
            if not stat:
                continue
            for o in mk.get("outcomes", []):
                if stat == "any_td":
                    if o["name"] != "Yes":
                        continue
                    side, line = "over", 0.5
                else:
                    side = {"Over": "over", "Under": "under"}.get(o["name"])
                    line = o.get("point")
                if side is None or line is None:
                    continue
                out.append({"game_id": game_id, "book": bk["key"], "stat": stat, "player": o.get("description", ""),
                            "norm": norm_name(o.get("description", "")), "side": side, "line": float(line), "odds": o["price"],
                            "updated": mk.get("last_update") or bk.get("last_update")})
    return out


def best_and_consensus(props: list[dict]) -> list[dict]:
    """Por (jugador, stat, línea): mejor cuota por lado y cuántas casas lo ofrecen. Si hay ambos lados en la misma casa,
    devuelve la probabilidad sin vig (método de potencia)."""
    from collections import defaultdict
    props = [p for p in props if str(p.get("odds") or "").strip()]      # sin momio no hay EV: solo sirve como línea
    grp = defaultdict(list)
    for p in props:
        grp[(p["game_id"], p["norm"], p["stat"], p["line"])].append(p)
    rows = []
    for (gid, nm, stat, line), L in grp.items():
        best = {}
        for p in L:
            d = OM.parse_odds(p["odds"])
            if p["side"] not in best or d > best[p["side"]]["dec"]:
                best[p["side"]] = {"dec": d, "book": p["book"], "odds": p["odds"]}
        novig = None
        by_book = defaultdict(dict)
        for p in L:
            by_book[p["book"]][p["side"]] = OM.parse_odds(p["odds"])
        nv = [OM.two_way_no_vig(v["over"], v["under"])[0] for v in by_book.values() if "over" in v and "under" in v]
        if nv:
            novig = sum(nv) / len(nv)
        rows.append({"game_id": gid, "norm": nm, "player": L[0]["player"], "stat": stat, "line": line, "best": best,
                     "n_books": len(by_book), "p_over_novig": novig})
    return rows


# ----------------------------------------------------------------------------- manual
MANUAL_FILE = CFG.DATA / "manual_odds.csv"
MANUAL_TEMPLATE = "game_id,player,stat,side,line,odds\n# ejemplo: 2026_15_CHI_BUF,Josh Allen,pass_yds,over,245.5,-115\n"


def load_manual(path: Path | None = None) -> list[dict]:
    path = path or MANUAL_FILE
    if not path.exists():
        return []
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(l for l in f if not l.startswith("#")):
            try:
                rows.append({"game_id": r["game_id"].strip(), "player": r["player"].strip(), "norm": norm_name(r["player"]),
                             "stat": r["stat"].strip(), "side": r["side"].strip().lower(), "line": float(r["line"]),
                             "odds": r["odds"].strip(), "book": "manual", "updated": datetime.now(timezone.utc).isoformat()})
            except Exception:
                continue
    return rows
