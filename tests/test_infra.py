"""Phase 7 gates: grace-period start finder, buildable Peak, and save/load."""
from __future__ import annotations

import json

import numpy as np

from config import DAY_TICKS, EngineConfig
from pipeline.provider import find_grace_start
from sim.state import GameState
from sim.weather import DayWeather


class FixedWeather:
    def __init__(self, dw: DayWeather):
        self._dw = dw

    def for_day(self, day: int) -> DayWeather:
        d = self._dw
        return DayWeather(day, d.temp_c, d.snow_quality, d.wind_kmh, d.lifts_open, d.storm_probability)


GOOD = DayWeather(0, -4.0, 0.9, 15.0, True, 0.0)


def _state(weather: DayWeather, **over) -> GameState:
    return GameState(EngineConfig(seed=7, **over), FixedWeather(weather), np.random.default_rng(7))


# --- grace-period start finder -----------------------------------------------
def test_find_grace_start_picks_the_cold_snowy_window():
    days = []
    for d in range(40):
        if 15 <= d < 29:  # the one good two-week stretch
            days.append(DayWeather(d, -6.0, 0.80, 10.0, True, 0.0))
        else:
            days.append(DayWeather(d, 8.0, 0.05, 10.0, True, 0.0))
    assert find_grace_start(days, window=14) == 15


# --- buildable High Peak -----------------------------------------------------
def test_peak_starts_locked():
    gs = _state(GOOD)
    ops = gs.compute_day_ops(0)
    assert gs.peak_unlocked is False
    assert ops.zones["peak"].unlocked is False
    assert ops.zones["peak"].runs_open is False
    assert ops.zones["lower"].unlocked is True


def test_build_peak_deducts_capital_and_unlocks():
    gs = _state(GOOD)
    cash0 = gs.cash
    assert gs.build_peak() is True
    assert gs.peak_unlocked is True
    assert gs.cash == round(cash0 - EngineConfig().peak_build_cost, 2)
    assert gs.build_peak() is False  # already built -> no-op


def test_build_peak_blocked_when_broke():
    gs = _state(GOOD, starting_cash=1_000.0)
    assert gs.build_peak() is False
    assert gs.peak_unlocked is False


def test_building_the_peak_adds_an_operating_lift_cost():
    locked = _state(GOOD)
    built = _state(GOOD, peak_unlocked=True)
    for _ in range(DAY_TICKS + 1):
        locked.step()
        built.step()
    assert built.last_day_pnl["costs"] > locked.last_day_pnl["costs"]


# --- save / load -------------------------------------------------------------
def test_save_load_is_byte_identical_and_continues_deterministically():
    gs = _state(GOOD, peak_unlocked=True)
    for _ in range(50):
        gs.step()
    fp_save = gs.fingerprint()
    payload = json.loads(json.dumps(gs.snapshot_state()))  # exercise JSON serialization too

    for _ in range(20):  # the original diverges after the save
        gs.step()

    restored = _state(GOOD, peak_unlocked=True)
    restored.restore_state(payload)
    assert restored.fingerprint() == fp_save  # restored == the save point exactly

    # And a reference run that never saved must match the restored continuation.
    ref = _state(GOOD, peak_unlocked=True)
    for _ in range(50):
        ref.step()
    ref_payload = json.loads(json.dumps(ref.snapshot_state()))
    for _ in range(30):
        ref.step()

    cont = _state(GOOD, peak_unlocked=True)
    cont.restore_state(ref_payload)
    for _ in range(30):
        cont.step()
    assert cont.fingerprint() == ref.fingerprint()
