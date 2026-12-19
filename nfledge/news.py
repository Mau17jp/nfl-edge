"""Titulares de la NFL desde el feed público de ESPN (sin clave). Solo se enlazan titulares y fuente; no se copia contenido."""
from __future__ import annotations
from datetime import datetime, timezone

import requests

from . import teams as T

URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/news"


def fetch_news(limit: int = 60) -> dict:
    try:
        r = requests.get(URL, params={"limit": limit}, timeout=20, headers={"User-Agent": "zona-edge/1.0"})
        r.raise_for_status()
        arts = r.json().get("articles", [])
    except Exception as e:                                  # noqa: BLE001
        return {"fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "ESPN", "error": str(e)[:120], "items": []}
    items = []
    for a in arts:
        teams = []
        for c in a.get("categories", []):
            if c.get("type") == "team" and c.get("team", {}).get("abbreviation"):
                teams.append(T.norm(c["team"]["abbreviation"]))
        link = (a.get("links", {}).get("web", {}) or {}).get("href")
        if not link:
            continue
        items.append({"title": a.get("headline", ""), "published": a.get("published"), "url": link, "teams": sorted(set(teams))})
    return {"fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "ESPN (feed público)", "items": items}
