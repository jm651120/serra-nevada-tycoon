"""Gold layer: aggregate Silver hourly rows into daily, game-ready records.

Each row is one game-day. Besides the raw daily aggregates required by the spec
(max/min temp, snow accumulation, storm probability), it also pre-computes the
exact fields the sim reads (temp_c, snow_quality, lifts_open) so for_day() is a
pure table lookup with no math in the hot loop.

Rebuilds the whole table each run so day_index stays a clean 0-based ordinal.
"""
from __future__ import annotations

import sqlite3
from collections import OrderedDict

from pipeline.config import LIFT_WIND_CLOSE_KMH


def _clip01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def storm_probability(wind_max_kmh: float, precip_mm: float, snowfall_cm: float) -> float:
    wind_term = _clip01((wind_max_kmh - 40.0) / 40.0)  # 40->0, 80->1
    precip_term = _clip01(precip_mm / 20.0)            # 20mm -> 1
    snow_term = _clip01(snowfall_cm / 15.0)            # 15cm -> 1
    return round(_clip01(0.40 * wind_term + 0.35 * precip_term + 0.25 * snow_term), 4)


def snow_quality(snowfall_cm: float, snow_depth_cm: float, temp_mean_c: float) -> float:
    fresh = _clip01(snowfall_cm / 12.0)
    base = _clip01(snow_depth_cm / 120.0)
    cold_bonus = _clip01((2.0 - temp_mean_c) / 8.0)   # +2°C -> 0, -6°C -> 1
    return round(_clip01(0.50 * fresh + 0.30 * base + 0.20 * cold_bonus), 4)


def build_gold(conn: sqlite3.Connection) -> int:
    rows = conn.execute(
        """SELECT ts, temperature_c, snowfall_cm, snow_depth_cm, wind_speed_kmh, precipitation_mm
           FROM weather_silver_hourly ORDER BY ts"""
    ).fetchall()

    by_day: "OrderedDict[str, list]" = OrderedDict()
    for r in rows:
        by_day.setdefault(r["ts"][:10], []).append(r)

    conn.execute("DELETE FROM weather_gold_daily")  # full rebuild

    count = 0
    for day_index, date in enumerate(sorted(by_day)):
        recs = by_day[date]
        temps = [x["temperature_c"] for x in recs if x["temperature_c"] is not None]
        winds = [x["wind_speed_kmh"] for x in recs if x["wind_speed_kmh"] is not None]
        depths = [x["snow_depth_cm"] for x in recs if x["snow_depth_cm"] is not None]
        snowfall_cm = sum((x["snowfall_cm"] or 0.0) for x in recs)
        precip_mm = sum((x["precipitation_mm"] or 0.0) for x in recs)

        if not temps:
            continue
        temp_max = max(temps)
        temp_min = min(temps)
        temp_mean = sum(temps) / len(temps)
        wind_max = max(winds) if winds else 0.0
        wind_mean = sum(winds) / len(winds) if winds else 0.0
        snow_depth_cm = max(depths) if depths else 0.0

        storm = storm_probability(wind_max, precip_mm, snowfall_cm)
        sq = snow_quality(snowfall_cm, snow_depth_cm, temp_mean)
        lifts_open = 1 if wind_max < LIFT_WIND_CLOSE_KMH else 0

        conn.execute(
            """INSERT INTO weather_gold_daily
               (date, day_index, temp_max_c, temp_min_c, temp_mean_c, snowfall_cm,
                snow_depth_cm, wind_max_kmh, wind_mean_kmh, precip_mm,
                storm_probability, snow_quality, lifts_open, temp_c)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                date,
                day_index,
                round(temp_max, 2),
                round(temp_min, 2),
                round(temp_mean, 2),
                round(snowfall_cm, 2),
                round(snow_depth_cm, 2),
                round(wind_max, 2),
                round(wind_mean, 2),
                round(precip_mm, 2),
                storm,
                sq,
                lifts_open,
                round(temp_mean, 2),
            ),
        )
        count += 1

    conn.commit()
    return count
