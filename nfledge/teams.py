"""Datos estáticos de equipos y estadios (abreviaturas de nflverse).

Las coordenadas son aproximadas (suficientes para pronóstico del clima y distancias de viaje).
`alt_ft` es la altitud aproximada del estadio en pies.
"""
from __future__ import annotations
import math

# abbr: (nombre, ciudad, lat, lon, huso horario IANA, altitud ft)
TEAMS: dict[str, tuple] = {
    "ARI": ("Cardinals", "Arizona", 33.5276, -112.2626, "America/Phoenix", 1100),
    "ATL": ("Falcons", "Atlanta", 33.7554, -84.4009, "America/New_York", 1050),
    "BAL": ("Ravens", "Baltimore", 39.2780, -76.6227, "America/New_York", 30),
    "BUF": ("Bills", "Buffalo", 42.7738, -78.7870, "America/New_York", 600),
    "CAR": ("Panthers", "Carolina", 35.2258, -80.8528, "America/New_York", 750),
    "CHI": ("Bears", "Chicago", 41.8623, -87.6167, "America/Chicago", 595),
    "CIN": ("Bengals", "Cincinnati", 39.0955, -84.5161, "America/New_York", 490),
    "CLE": ("Browns", "Cleveland", 41.5061, -81.6995, "America/New_York", 580),
    "DAL": ("Cowboys", "Dallas", 32.7473, -97.0945, "America/Chicago", 600),
    "DEN": ("Broncos", "Denver", 39.7439, -105.0201, "America/Denver", 5280),
    "DET": ("Lions", "Detroit", 42.3400, -83.0456, "America/New_York", 600),
    "GB": ("Packers", "Green Bay", 44.5013, -88.0622, "America/Chicago", 640),
    "HOU": ("Texans", "Houston", 29.6847, -95.4107, "America/Chicago", 50),
    "IND": ("Colts", "Indianapolis", 39.7601, -86.1639, "America/New_York", 715),
    "JAX": ("Jaguars", "Jacksonville", 30.3239, -81.6373, "America/New_York", 15),
    "KC": ("Chiefs", "Kansas City", 39.0489, -94.4839, "America/Chicago", 800),
    "LAC": ("Chargers", "Los Angeles", 33.9535, -118.3392, "America/Los_Angeles", 100),
    "LA": ("Rams", "Los Angeles", 33.9535, -118.3392, "America/Los_Angeles", 100),
    "LV": ("Raiders", "Las Vegas", 36.0909, -115.1833, "America/Los_Angeles", 2000),
    "MIA": ("Dolphins", "Miami", 25.9580, -80.2389, "America/New_York", 10),
    "MIN": ("Vikings", "Minnesota", 44.9735, -93.2575, "America/Chicago", 830),
    "NE": ("Patriots", "New England", 42.0909, -71.2643, "America/New_York", 290),
    "NO": ("Saints", "Nueva Orleans", 29.9511, -90.0812, "America/Chicago", 5),
    "NYG": ("Giants", "Nueva York", 40.8135, -74.0745, "America/New_York", 10),
    "NYJ": ("Jets", "Nueva York", 40.8135, -74.0745, "America/New_York", 10),
    "PHI": ("Eagles", "Filadelfia", 39.9008, -75.1675, "America/New_York", 40),
    "PIT": ("Steelers", "Pittsburgh", 40.4468, -80.0158, "America/New_York", 730),
    "SEA": ("Seahawks", "Seattle", 47.5952, -122.3316, "America/Los_Angeles", 20),
    "SF": ("49ers", "San Francisco", 37.4033, -121.9694, "America/Los_Angeles", 20),
    "TB": ("Buccaneers", "Tampa Bay", 27.9759, -82.5033, "America/New_York", 40),
    "TEN": ("Titans", "Tennessee", 36.1665, -86.7713, "America/Chicago", 450),
    "WAS": ("Commanders", "Washington", 38.9076, -76.8645, "America/New_York", 100),
}

# Normaliza abreviaturas históricas a las actuales de nflverse
ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA", "WSH": "WAS", "JAC": "JAX"}

# Sedes neutrales/internacionales frecuentes: palabra clave del estadio -> (lat, lon, tz, alt_ft)
NEUTRAL_VENUES = {
    "tottenham": (51.6043, -0.0662, "Europe/London", 100),
    "wembley": (51.5560, -0.2796, "Europe/London", 100),
    "twickenham": (51.4559, -0.3415, "Europe/London", 50),
    "allianz arena": (48.2188, 11.6247, "Europe/Berlin", 1700),
    "deutsche bank": (50.0686, 8.6455, "Europe/Berlin", 380),
    "bernab": (40.4531, -3.6883, "Europe/Madrid", 2300),
    "azteca": (19.3029, -99.1505, "America/Mexico_City", 7350),
    "banorte": (19.3029, -99.1505, "America/Mexico_City", 7350),
    "maracan": (-22.9122, -43.2302, "America/Sao_Paulo", 30),
    "neo quimica": (-23.5453, -46.4742, "America/Sao_Paulo", 2400),
    "croke": (53.3609, -6.2514, "Europe/Dublin", 50),
    "melbourne": (-37.8200, 144.9834, "Australia/Melbourne", 10),
    "mcg": (-37.8200, 144.9834, "Australia/Melbourne", 10),
    "tom benson": (40.8216, -81.3978, "America/New_York", 1100),
    "hall of fame": (40.8216, -81.3978, "America/New_York", 1100),
    "stade de france": (48.9245, 2.3601, "Europe/Paris", 130),
    "corinthians": (-23.5453, -46.4742, "America/Sao_Paulo", 2400),
    "bayern": (48.2188, 11.6247, "Europe/Berlin", 1700),
    "cricket ground": (-37.8200, 144.9834, "Australia/Melbourne", 10),
    "estadio": (19.3029, -99.1505, "America/Mexico_City", 7350),
    # estadios nacionales usados como sede neutral (Super Bowl, traslados)
    "mercedes-benz stadium": (33.7554, -84.4009, "America/New_York", 1050),
    "metlife": (40.8135, -74.0745, "America/New_York", 10),
    "hard rock": (25.9580, -80.2389, "America/New_York", 10),
    "state farm": (33.5276, -112.2626, "America/Phoenix", 1100),
    "raymond james": (27.9759, -82.5033, "America/New_York", 40),
    "acrisure": (40.4468, -80.0158, "America/New_York", 730),
    "firstenergy": (41.5061, -81.6995, "America/New_York", 580),
    "lucas oil": (39.7601, -86.1639, "America/New_York", 715),
    "levi": (37.4033, -121.9694, "America/Los_Angeles", 20),
    "tiaa": (30.3239, -81.6373, "America/New_York", 15),
    "everbank": (30.3239, -81.6373, "America/New_York", 15),
    "superdome": (29.9511, -90.0812, "America/Chicago", 5),
    "allegiant": (36.0909, -115.1833, "America/Los_Angeles", 2000),
    "sofi": (33.9535, -118.3392, "America/Los_Angeles", 100),
}


def norm(abbr: str) -> str:
    return ALIASES.get(abbr, abbr)


def team_name(abbr: str) -> str:
    t = TEAMS.get(norm(abbr))
    return f"{t[1]} {t[0]}" if t and t[1] != t[0] else (t[0] if t else abbr)


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def venue_info(home_abbr: str, stadium: str | None = None, neutral: bool = False) -> dict:
    """Coordenadas/huso/altitud del estadio. Si es sede neutral conocida usa esa; si no, la del local."""
    home = norm(home_abbr)
    base = TEAMS.get(home)
    if stadium and neutral:
        s = str(stadium).lower()
        for key, (lat, lon, tz, alt) in NEUTRAL_VENUES.items():
            if key in s:
                return {"lat": lat, "lon": lon, "tz": tz, "alt_ft": alt, "mapped": True, "neutral": True}
        return {**({"lat": base[2], "lon": base[3], "tz": base[4], "alt_ft": base[5]} if base else
                   {"lat": None, "lon": None, "tz": "America/New_York", "alt_ft": 0}), "mapped": False, "neutral": True}
    if base is None:
        return {"lat": None, "lon": None, "tz": "America/New_York", "alt_ft": 0, "mapped": False, "neutral": False}
    return {"lat": base[2], "lon": base[3], "tz": base[4], "alt_ft": base[5], "mapped": True, "neutral": False}


def travel_km(team: str, venue: dict) -> float:
    t = TEAMS.get(norm(team))
    if not t or venue.get("lat") is None:
        return 0.0
    return haversine_km(t[2], t[3], venue["lat"], venue["lon"])


def tz_shift_hours(team: str, venue: dict) -> float:
    """Diferencia de huso horario (horas) entre la ciudad del equipo y el estadio (positivo = viaja hacia el este)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    t = TEAMS.get(norm(team))
    if not t:
        return 0.0
    ref = datetime(2026, 1, 15, 12, 0)  # invierno; suficiente para diferencias relativas
    a = ZoneInfo(t[4]).utcoffset(ref).total_seconds() / 3600
    b = ZoneInfo(venue["tz"]).utcoffset(ref).total_seconds() / 3600
    return b - a
