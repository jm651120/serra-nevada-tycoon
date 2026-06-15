"""Gold-backed weather provider + the factory that chooses a source.

This is the bridge between the pipeline and the sim. It reads the Gold table
ONCE at construction into memory, then serves DayWeather objects from RAM — so
the game's hot loop never touches SQLite (TDD §4: no DB in the tick) and
for_day() stays a pure, deterministic function of the day index.

Dependency direction: this module imports from `sim` (DayWeather), never the
other way round. The sim core has no idea SQLite exists.
"""
from __future__ import annotations

from pathlib import Path

from pipeline.config import DEFAULT_DB
from pipeline.db import connect, gold_row_count
from sim.weather import DayWeather, WeatherModel, WeatherProvider

GRACE_WINDOW = 14  # days


def find_grace_start(days: list[DayWeather], window: int = GRACE_WINDOW) -> int:
    """Index where the easiest stretch begins — the `window`-day run with the best
    natural snow and the coldest temperatures, so the player can bank capital
    before the warm weeks hit. Pure helper over the loaded Gold days."""
    n = len(days)
    if n <= window:
        return 0
    best_i, best_score = 0, float("-inf")
    for i in range(n - window + 1):
        seg = days[i:i + window]
        avg_snow = sum(d.snow_quality for d in seg) / window
        avg_temp = sum(d.temp_c for d in seg) / window
        score = avg_snow - avg_temp / 20.0  # snowy + cold -> high score
        if score > best_score:
            best_score, best_i = score, i
    return best_i


class GoldWeatherProvider:
    def __init__(self, db_path: str | Path = DEFAULT_DB, start_day: int | None = 0):
        conn = connect(db_path)
        try:
            rows = conn.execute(
                """SELECT day_index, temp_c, snow_quality, wind_max_kmh, lifts_open,
                          storm_probability
                   FROM weather_gold_daily ORDER BY day_index"""
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            raise ValueError(
                f"Gold table is empty at {db_path}. Run: python -m pipeline.ingest [--offline]"
            )

        self._days = [
            DayWeather(
                day=int(r["day_index"]),
                temp_c=float(r["temp_c"]),
                snow_quality=float(r["snow_quality"]),
                wind_kmh=float(r["wind_max_kmh"]),
                lifts_open=bool(r["lifts_open"]),
                storm_probability=float(r["storm_probability"]),
            )
            for r in rows
        ]
        self.n_days = len(self._days)
        # start_day=None -> auto "grace period" (the easiest window).
        if start_day is None:
            self.start_day = find_grace_start(self._days)
            graced = " · grace-start"
        else:
            self.start_day = int(start_day)
            graced = ""
        offset = f", start day {self.start_day}{graced}" if (self.start_day or graced) else ""
        self.label = f"gold ({self.n_days} days from {Path(db_path).name}{offset})"

    def for_day(self, day: int) -> DayWeather:
        # start_day shifts which real day is sim-day-0 (skip warm anomalies).
        # Season loops if the sim outruns the range; still a pure function of
        # `day`, so determinism holds.
        base = self._days[(day + self.start_day) % self.n_days]
        return DayWeather(
            day=int(day),
            temp_c=base.temp_c,
            snow_quality=base.snow_quality,
            wind_kmh=base.wind_kmh,
            lifts_open=base.lifts_open,
            storm_probability=base.storm_probability,
        )


def make_weather_provider(
    mode: str = "auto",
    db_path: str | Path = DEFAULT_DB,
    seed: int = 42,
    start_day: int | None = 0,
) -> WeatherProvider:
    """Composition-root factory.

    mode="synthetic" -> seeded generator
    mode="gold"      -> Gold table (errors if empty)
    mode="auto"      -> Gold if populated, else synthetic fallback
    start_day        -> offset into the season; None = auto grace-period start (gold)
    """
    if mode == "synthetic":
        return WeatherModel(seed, start_day or 0)
    if mode == "gold":
        return GoldWeatherProvider(db_path, start_day)
    if mode == "auto":
        if gold_row_count(db_path) > 0:
            return GoldWeatherProvider(db_path, start_day)
        return WeatherModel(seed, start_day or 0)
    raise ValueError(f"unknown weather mode: {mode!r}")
