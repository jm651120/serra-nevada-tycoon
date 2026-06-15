"""Offline sample generator.

Produces a payload byte-shaped exactly like the Open-Meteo archive response, so
the Bronze -> Silver -> Gold code path is identical whether the data came from
the network or from here. Used by `ingest.py --offline` (when there is no
internet) and by the test suite (so tests never touch the network).

The values are synthetic but plausible; this is NOT a substitute for the real
fetch, just a stand-in with the same schema and units (temperature °C, snowfall
cm, snow_depth metres, wind km/h, precipitation mm).
"""
from __future__ import annotations

import datetime as dt
import math
import random


def sample_open_meteo_response(start_date: str, end_date: str, seed: int = 7) -> dict:
    d0 = dt.date.fromisoformat(start_date)
    d1 = dt.date.fromisoformat(end_date)
    days = (d1 - d0).days + 1
    rng = random.Random(seed)

    times: list[str] = []
    temp: list[float | None] = []
    snowfall: list[float] = []
    snow_depth: list[float] = []  # metres (as Open-Meteo returns it)
    wind: list[float | None] = []
    precip: list[float] = []

    base_depth_m = 0.40
    for di in range(days):
        day = d0 + dt.timedelta(days=di)
        day_mean = rng.uniform(-6.0, 2.0)
        storm = rng.random() < 0.25
        for h in range(24):
            t = day_mean + 4.0 * math.sin((h - 9) / 24 * 2 * math.pi) + rng.uniform(-1.0, 1.0)
            w = abs(rng.gauss(55.0 if storm else 25.0, 12.0))
            p = max(0.0, rng.gauss(2.5 if storm else 0.2, 2.0))
            sf = round(p * (0.8 if t < 1.0 else 0.0), 2)  # precip falls as snow when cold (cm)
            base_depth_m = max(0.0, base_depth_m + sf / 100.0 - 0.004)  # accumulate, slow melt
            times.append(f"{day.isoformat()}T{h:02d}:00")
            temp.append(round(t, 1))
            snowfall.append(sf)
            snow_depth.append(round(base_depth_m, 3))
            wind.append(round(w, 1))
            precip.append(round(p, 2))

    # Inject a few gaps so the Silver imputation path is exercised.
    for i in range(0, len(times), 97):
        temp[i] = None
    for i in range(0, len(times), 131):
        wind[i] = None

    return {
        "latitude": 37.1,
        "longitude": -3.4,
        "elevation": 2100.0,
        "timezone": "Europe/Madrid",
        "timezone_abbreviation": "CET",
        "utc_offset_seconds": 3600,
        "hourly_units": {
            "time": "iso8601",
            "temperature_2m": "°C",
            "snowfall": "cm",
            "snow_depth": "m",
            "wind_speed_10m": "km/h",
            "precipitation": "mm",
        },
        "hourly": {
            "time": times,
            "temperature_2m": temp,
            "snowfall": snowfall,
            "snow_depth": snow_depth,
            "wind_speed_10m": wind,
            "precipitation": precip,
        },
    }
