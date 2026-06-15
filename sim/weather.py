"""Weather for the simulation: the data type, the interface, and the synthetic
provider.

Two interchangeable providers share one interface (WeatherProvider):
  - WeatherModel       : seeded synthetic generator (offline / fallback / tests)
  - GoldWeatherProvider: reads real data from the SQLite Gold table (pipeline/)

The sim core depends ONLY on this module (DayWeather + WeatherProvider). It does
not import the pipeline and has no idea SQLite exists — dependency points
pipeline -> sim, never the reverse. Both providers make for_day() a pure
function of the day index, so the simulation stays deterministic regardless of
where the weather comes from.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class DayWeather:
    day: int
    temp_c: float              # mid-mountain temperature
    snow_quality: float        # 0..1, fresh powder = high
    wind_kmh: float
    lifts_open: bool           # high wind closes the lifts
    storm_probability: float = 0.0  # 0..1, drives arrivals + dissatisfaction

    @property
    def summary(self) -> str:
        if not self.lifts_open:
            return f"high winds ({self.wind_kmh:.0f} km/h), lifts closed"
        if self.storm_probability > 0.6:
            return f"storm rolling in, {self.temp_c:.0f}°C"
        if self.snow_quality > 0.7:
            return f"fresh powder, {self.temp_c:.0f}°C"
        if self.temp_c > 5:
            return f"warm and slushy, {self.temp_c:.0f}°C"
        return f"packed snow, {self.temp_c:.0f}°C"


class WeatherProvider(Protocol):
    """Anything the sim can read weather from. Both providers satisfy this."""

    def for_day(self, day: int) -> DayWeather: ...


class WeatherModel:
    """Seeded stochastic weather, used when no ingested data is available.
    Weather for a given day is a pure function of (seed, day), so it is identical
    regardless of access order — which keeps the simulation deterministic.
    """

    label = "synthetic (seeded)"

    def __init__(self, seed: int, start_day: int = 0):
        self._seed = int(seed)
        self._start_day = int(start_day)

    def for_day(self, day: int) -> DayWeather:
        rng = np.random.default_rng([self._seed, int(day) + self._start_day])
        temp = float(rng.normal(-2.0, 4.0))
        bias = 0.30 if temp < -1.0 else -0.10
        snow_quality = float(np.clip(rng.beta(2.0, 2.0) + bias, 0.0, 1.0))
        wind = float(abs(rng.normal(20.0, 18.0)))
        lifts_open = wind < 60.0
        storm = float(np.clip((wind - 35.0) / 50.0, 0.0, 1.0))
        return DayWeather(int(day), temp, snow_quality, wind, lifts_open, storm)
