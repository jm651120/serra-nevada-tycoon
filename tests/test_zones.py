"""Phase 6 gates: two-zone topology and persona/zone coupling.

- High Peak: colder, snowier, but exposed (wind closes it easily).
- Lower Slopes: warmer, sheltered (survives wind).
- Experts prefer the Peak and rage when it is wind-shut; beginners are happy on
  the Lower Slopes and don't care about the Peak.
"""
from __future__ import annotations

import numpy as np

from config import DAY_TICKS, EngineConfig
from sim.state import GameState
from sim.weather import DayWeather
from sim.zones import all_zone_ops


class FixedWeather:
    def __init__(self, dw: DayWeather):
        self._dw = dw

    def for_day(self, day: int) -> DayWeather:
        d = self._dw
        return DayWeather(day, d.temp_c, d.snow_quality, d.wind_kmh, d.lifts_open, d.storm_probability)


CALM = DayWeather(0, -4.0, 0.60, 20.0, True, 0.0)    # low wind: both open
WINDY = DayWeather(0, -4.0, 0.90, 50.0, True, 0.0)   # wind 50: Peak (×1.4=70) shut, Lower (×0.7=35) open


# --- topology ----------------------------------------------------------------
def test_high_peak_is_colder_and_snowier():
    z = all_zone_ops(CALM, cannons_owned=False)
    assert z["peak"].temp_c < z["lower"].temp_c
    assert z["peak"].natural_snow >= z["lower"].natural_snow


def test_high_peak_is_more_wind_prone_than_lower_slopes():
    z = all_zone_ops(WINDY, cannons_owned=False)
    assert z["peak"].runs_open is False   # exposed -> wind shuts it
    assert z["lower"].runs_open is True    # sheltered -> stays open


# --- persona / zone coupling -------------------------------------------------
def test_experts_prefer_the_peak_others_the_lower():
    gs = GameState(EngineConfig(seed=3), FixedWeather(CALM), np.random.default_rng(3))
    skills = gs.pa["skill"][gs.persona_id]
    assert np.array_equal(gs.prefers_peak, skills >= 0.6)
    assert gs.prefers_peak.any() and (~gs.prefers_peak).any()  # a mix in the crowd


def test_experts_rage_when_peak_shut_but_lower_crowd_stays_happy():
    # Peak must be BUILT for the wind-shut rage (a locked Peak is a different thing).
    gs = GameState(EngineConfig(seed=3, peak_unlocked=True), FixedWeather(WINDY), np.random.default_rng(3))
    for _ in range(DAY_TICKS):
        gs.step()
    experts = gs.prefers_peak & gs.visited_today
    lower_crowd = (~gs.prefers_peak) & gs.visited_today
    assert experts.any() and lower_crowd.any()
    # Peak denied -> experts sour; the Lower-Slopes crowd is content.
    assert gs.satisfaction[experts].mean() < gs.satisfaction[lower_crowd].mean()


def test_wind_shut_peak_drives_expert_complaints():
    gs = GameState(EngineConfig(seed=3, peak_unlocked=True), FixedWeather(WINDY), np.random.default_rng(3))
    events = []
    for _ in range(DAY_TICKS):
        events += gs.step()
    assert any(("High Peak" in e.zone) or ("wind-shut" in e.reason) for e in events)


def test_zone_simulation_is_deterministic():
    def run() -> tuple:
        gs = GameState(EngineConfig(seed=9), FixedWeather(WINDY), np.random.default_rng(9))
        for _ in range(120):
            gs.step()
        return gs.fingerprint()

    assert run() == run()
