"""Silver layer: clean + normalize Bronze into tidy hourly rows.

- Parses the raw Open-Meteo JSON.
- Normalizes units (snow_depth metres -> cm; the rest are requested in target
  units already).
- Handles missing values: temperature / snow_depth / wind are linearly
  interpolated (forward/back-filled at the ends); snowfall / precipitation gaps
  are treated as zero. Imputed hours are flagged.
- Idempotent: upserts by timestamp, so re-running is safe.
"""
from __future__ import annotations

import json
import sqlite3


def _linear_impute(vals: list) -> tuple[list[float], list[bool]]:
    """Linear interpolation with end fill. Returns (filled, imputed_mask)."""
    n = len(vals)
    mask = [v is None for v in vals]
    known = [i for i, v in enumerate(vals) if v is not None]
    if not known:
        return [0.0] * n, [True] * n

    out: list[float] = [0.0] * n
    for i, v in enumerate(vals):
        if v is not None:
            out[i] = float(v)
    # Fill leading/trailing gaps with the nearest known value.
    for i in range(0, known[0]):
        out[i] = float(vals[known[0]])
    for i in range(known[-1] + 1, n):
        out[i] = float(vals[known[-1]])
    # Interpolate interior gaps.
    for a, b in zip(known, known[1:]):
        if b == a + 1:
            continue
        va, vb, span = float(vals[a]), float(vals[b]), (b - a)
        for k in range(a + 1, b):
            out[k] = va + (vb - va) * (k - a) / span
    return out, mask


def _zero_fill(vals: list) -> tuple[list[float], list[bool]]:
    mask = [v is None for v in vals]
    out = [0.0 if v is None else float(v) for v in vals]
    return out, mask


def build_silver(conn: sqlite3.Connection, bronze_id: int | None = None) -> int:
    if bronze_id is None:
        rows = conn.execute("SELECT id, raw_json FROM weather_bronze ORDER BY id").fetchall()
    else:
        rows = conn.execute("SELECT id, raw_json FROM weather_bronze WHERE id = ?", (bronze_id,)).fetchall()

    total = 0
    for row in rows:
        data = json.loads(row["raw_json"])
        hourly = data.get("hourly") or {}
        times = hourly.get("time") or []
        if not times:
            continue
        n = len(times)

        temp_f, temp_m = _linear_impute(hourly.get("temperature_2m") or [None] * n)
        depth_f, depth_m = _linear_impute(hourly.get("snow_depth") or [None] * n)
        wind_f, wind_m = _linear_impute(hourly.get("wind_speed_10m") or [None] * n)
        snow_f, snow_m = _zero_fill(hourly.get("snowfall") or [None] * n)
        prec_f, prec_m = _zero_fill(hourly.get("precipitation") or [None] * n)

        for i, ts in enumerate(times):
            imputed = temp_m[i] or depth_m[i] or wind_m[i] or snow_m[i] or prec_m[i]
            conn.execute(
                """INSERT INTO weather_silver_hourly
                   (ts, temperature_c, snowfall_cm, snow_depth_cm, wind_speed_kmh,
                    precipitation_mm, is_imputed, source_bronze_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(ts) DO UPDATE SET
                     temperature_c    = excluded.temperature_c,
                     snowfall_cm      = excluded.snowfall_cm,
                     snow_depth_cm    = excluded.snow_depth_cm,
                     wind_speed_kmh   = excluded.wind_speed_kmh,
                     precipitation_mm = excluded.precipitation_mm,
                     is_imputed       = excluded.is_imputed,
                     source_bronze_id = excluded.source_bronze_id""",
                (
                    ts,
                    round(temp_f[i], 3),
                    round(snow_f[i], 3),
                    round(depth_f[i] * 100.0, 3),  # metres -> cm
                    round(wind_f[i], 3),
                    round(prec_f[i], 3),
                    int(bool(imputed)),
                    int(row["id"]),
                ),
            )
            total += 1

    conn.commit()
    return total
