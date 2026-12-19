"""Clima por partido con Open-Meteo (gratis, sin API key).

- Histórico (entrenamiento): archive-api.open-meteo.com (reanálisis ERA5), una descarga por estadio y temporada.
- Pronóstico (partidos futuros): api.open-meteo.com, hasta 16 días. Se toma la ventana kickoff → kickoff+3 h.
- Los estadios de techo cerrado/domo no usan clima exterior.

Limitación: reanálisis ≠ pronóstico. El histórico no incluye viento "de cancha", y el pronóstico a >5 días
tiene incertidumbre; la app marca la antigüedad del pronóstico.
"""
from __future__ import annotations
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from . import config

WX = config.CACHE / "weather"
WX.mkdir(parents=True, exist_ok=True)
HOURLY = "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,snowfall,wind_speed_10m,wind_gusts_10m,weather_code"
UNITS = "&wind_speed_unit=mph&temperature_unit=fahrenheit&precipitation_unit=inch&timezone=UTC"
ET = ZoneInfo("America/New_York")


def kickoff_utc(gameday, gametime) -> pd.Timestamp:
    """gametime del calendario nflverse está en hora del Este."""
    try:
        hh, mm = str(gametime).split(":")[:2]
        d = pd.Timestamp(gameday).to_pydatetime().replace(hour=int(hh), minute=int(mm), tzinfo=ET)
    except Exception:
        d = pd.Timestamp(gameday).to_pydatetime().replace(hour=13, minute=0, tzinfo=ET)
    return pd.Timestamp(d.astimezone(timezone.utc)).tz_localize(None)


def _vk(lat, lon) -> str:
    return f"{lat:.2f}_{lon:.2f}"


def _get(url: str, retries: int = 2) -> dict | None:
    for i in range(retries):
        try:
            r = requests.get(url, timeout=25)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                time.sleep(8 * (i + 1))
                continue
            return None
        except requests.RequestException:
            time.sleep(2 * (i + 1))
    return None


def _frame(js: dict | None) -> pd.DataFrame:
    if not js or "hourly" not in js:
        return pd.DataFrame()
    h = pd.DataFrame(js["hourly"])
    h["time"] = pd.to_datetime(h["time"])
    return h


def fetch_history(lat: float, lon: float, season: int, force: bool = False) -> pd.DataFrame:
    f = WX / f"hist_{_vk(lat, lon)}_{season}.parquet"
    if f.exists() and not force:
        return pd.read_parquet(f)
    start, end = f"{season}-08-25", f"{season + 1}-02-20"
    today = datetime.now(timezone.utc).date()
    end_d = min(pd.Timestamp(end).date(), today)
    url = (f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
           f"&start_date={start}&end_date={end_d}&hourly={HOURLY}{UNITS}")
    df = _frame(_get(url))
    if len(df):
        # El archivo ERA5 llega con ~5 días de retraso: los últimos valores pueden venir vacíos
        df = df[df["temperature_2m"].notna()]
        if season < today.year - (0 if today.month >= 3 else 1):   # temporada cerrada → cachear
            df.to_parquet(f, index=False)
    time.sleep(0.4)
    return df


def fetch_forecast(lat: float, lon: float) -> pd.DataFrame:
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&hourly={HOURLY}{UNITS}"
           f"&forecast_days=16&past_days=7")
    return _frame(_get(url))


def _window_stats(h: pd.DataFrame, ko: pd.Timestamp, hours: int = 3) -> dict | None:
    if h is None or not len(h):
        return None
    w = h[(h["time"] >= ko.floor("h")) & (h["time"] <= ko.floor("h") + pd.Timedelta(hours=hours))]
    w = w[w["temperature_2m"].notna()]
    if not len(w):
        return None
    return {
        "wx_temp": float(w["temperature_2m"].mean()),
        "wx_apparent": float(w["apparent_temperature"].mean()),
        "wx_humidity": float(w["relative_humidity_2m"].mean()),
        "wx_wind": float(w["wind_speed_10m"].mean()),
        "wx_gust": float(w["wind_gusts_10m"].max()),
        "wx_precip": float(w["precipitation"].sum()),
        "wx_snow": float(w["snowfall"].sum()),
        "wx_code": int(w["weather_code"].max()) if "weather_code" in w else 0,
    }


HISTORY_FILE = config.LEDGER / "weather_history.csv"
WX_COLS = ["wx_temp", "wx_apparent", "wx_humidity", "wx_wind", "wx_gust", "wx_precip", "wx_snow", "wx_code"]


def _cached_history(lat, lon, season) -> pd.DataFrame | None:
    f = WX / f"hist_{_vk(lat, lon)}_{season}.parquet"
    return pd.read_parquet(f) if f.exists() else None


def attach_weather(ctx: pd.DataFrame, backfill_max: int = 0, verbose: bool = True) -> pd.DataFrame:
    """Añade columnas wx_* a cada partido.

    Orden de prioridad para partidos YA jugados: (1) historial guardado, (2) caché de reanálisis Open-Meteo,
    (3) descarga controlada (backfill_max llamadas por ejecución), (4) temperatura/viento reales del calendario nflverse.
    Para partidos futuros: pronóstico de Open-Meteo (si está disponible)."""
    ctx = ctx.copy()
    for c in WX_COLS:
        ctx[c] = np.nan
    ctx["wx_source"] = ""
    ctx["wx_fetched_at"] = ""
    ctx["kickoff_utc"] = [kickoff_utc(d, t) for d, t in zip(ctx["gameday"], ctx["gametime"])]
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="minutes")

    hist = pd.read_csv(HISTORY_FILE) if HISTORY_FILE.exists() else pd.DataFrame(columns=["game_id", "wx_source"] + WX_COLS)
    hist_ix = hist.set_index("game_id") if len(hist) else hist
    new_rows = []
    fc_cache: dict[str, pd.DataFrame] = {}
    cache_mem: dict[tuple, pd.DataFrame | None] = {}
    fetched = 0
    for i, r in ctx.iterrows():
        if r["roof_closed"] >= 0.99 or pd.isna(r["venue_lat"]):
            continue
        ko, vk = r["kickoff_utc"], _vk(r["venue_lat"], r["venue_lon"])
        if r["played"] or ko < now - pd.Timedelta(days=1):
            # ---- histórico
            if len(hist_ix) and r["game_id"] in hist_ix.index:
                row = hist_ix.loc[r["game_id"]]
                for c in WX_COLS:
                    ctx.at[i, c] = row.get(c, np.nan)
                ctx.at[i, "wx_source"] = row.get("wx_source", "historial")
                continue
            key = (vk, int(r["season"]))
            if key not in cache_mem:
                cache_mem[key] = _cached_history(r["venue_lat"], r["venue_lon"], int(r["season"]))
                if cache_mem[key] is None and fetched < backfill_max and r["season"] < now.year:
                    cache_mem[key] = fetch_history(r["venue_lat"], r["venue_lon"], int(r["season"]))
                    fetched += 1
            st = _window_stats(cache_mem[key], ko) if cache_mem[key] is not None else None
            if st:
                for k, v in st.items():
                    ctx.at[i, k] = v
                ctx.at[i, "wx_source"] = "reanálisis"
                new_rows.append({"game_id": r["game_id"], "wx_source": "reanálisis", **st})
            elif pd.notna(r.get("temp")) and pd.notna(r.get("wind")):
                ctx.at[i, "wx_temp"], ctx.at[i, "wx_wind"] = r["temp"], r["wind"]
                ctx.at[i, "wx_source"] = "nflverse (medido)"
        else:
            # ---- pronóstico
            if ko - now > pd.Timedelta(days=15):
                continue
            if vk not in fc_cache:
                fc_cache[vk] = fetch_forecast(r["venue_lat"], r["venue_lon"])
                time.sleep(0.15)
            st = _window_stats(fc_cache[vk], ko)
            if st:
                for k, v in st.items():
                    ctx.at[i, k] = v
                ctx.at[i, "wx_source"] = "pronóstico"
                ctx.at[i, "wx_fetched_at"] = now_iso
    if new_rows:
        h2 = pd.concat([hist, pd.DataFrame(new_rows)], ignore_index=True).drop_duplicates("game_id", keep="last")
        h2.to_csv(HISTORY_FILE, index=False, float_format="%.3f")
    if verbose:
        n = (ctx["wx_source"] != "").sum()
        print(f"  clima: {n} partidos con dato (backfill {fetched} llamadas)")
    return ctx
