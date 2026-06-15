"""Phase 3 gates: the operational economy reacts to weather and pricing, and
stays deterministic.

Uses a fixed-weather stub so each scenario is controlled and offline (no DB).
"""
from __future__ import annotations

import numpy as np

from config import DAY_TICKS, EngineConfig
from sim.state import GameState
from sim.weather import DayWeather


class FixedWeather:
    """Returns the same conditions every day (with the requested day index)."""

    def __init__(self, dw: DayWeather):
        self._dw = dw

    def for_day(self, day: int) -> DayWeather:
        d = self._dw
        return DayWeather(day, d.temp_c, d.snow_quality, d.wind_kmh, d.lifts_open, d.storm_probability)


GOOD = DayWeather(0, temp_c=-4.0, snow_quality=0.9, wind_kmh=15.0, lifts_open=True, storm_probability=0.0)
# Wind 130 closes BOTH zones (the sheltered Lower Slopes survives wind ~80).
STORM = DayWeather(0, temp_c=-2.0, snow_quality=0.5, wind_kmh=130.0, lifts_open=False, storm_probability=0.95)


def _state(weather, **cfg_over) -> tuple[GameState, EngineConfig]:
    cfg = EngineConfig(seed=7, n_agents=50, **cfg_over)
    return GameState(cfg, weather, np.random.default_rng(7)), cfg


def _run_one_day(state: GameState) -> None:
    # A full day, plus the first tick of the next day so _close_day fires.
    for _ in range(DAY_TICKS + 1):
        state.step()


def test_closed_lifts_sell_no_passes_and_burn_cash():
    state, cfg = _state(FixedWeather(STORM))
    _run_one_day(state)
    pnl = state.last_day_pnl
    assert pnl["passes"] == 0          # both zones closed -> no lift passes sold
    assert pnl["open_zones"] == 0
    assert state.cash < cfg.starting_cash  # fixed + standby costs, ~no revenue


def test_open_good_cheap_day_sells_passes_and_earns_revenue():
    state, _ = _state(FixedWeather(GOOD), lift_price=30.0)
    _run_one_day(state)
    pnl = state.last_day_pnl
    assert pnl["passes"] > 0
    assert pnl["revenue"] > 0


def test_higher_price_reduces_pass_sales():
    cheap, _ = _state(FixedWeather(GOOD), lift_price=25.0)
    pricey, _ = _state(FixedWeather(GOOD), lift_price=85.0)
    _run_one_day(cheap)
    _run_one_day(pricey)
    # Price-sensitive personas show up less and buy fewer passes when gouged.
    assert cheap.last_day_pnl["passes"] >= pricey.last_day_pnl["passes"]
    assert cheap.last_day_pnl["visitors"] >= pricey.last_day_pnl["visitors"]


def test_cash_equals_starting_plus_profit():
    state, cfg = _state(FixedWeather(GOOD), lift_price=40.0)
    _run_one_day(state)
    pnl = state.last_day_pnl
    assert abs(pnl["profit"] - (pnl["revenue"] - pnl["costs"])) < 1e-6
    assert abs(state.cash - (cfg.starting_cash + pnl["profit"])) < 1e-6


def test_economy_is_deterministic():
    def run() -> tuple:
        state, _ = _state(FixedWeather(GOOD), lift_price=50.0)
        for _ in range(120):
            state.step()
        return state.fingerprint()

    assert run() == run()
