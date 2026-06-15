"""Phase 4/6 gates: marketing + snow cannons, in the two-zone world.

Cannons are tested per-zone via compute_day_ops; the Lower Slopes are the zone
that needs snowmaking (warm, low natural snow), while the High Peak stays open on
natural snow unless the wind shuts it.
"""
from __future__ import annotations

import numpy as np

from config import DAY_TICKS, EngineConfig
from sim.state import GameState
from sim.weather import DayWeather


class FixedWeather:
    def __init__(self, dw: DayWeather):
        self._dw = dw

    def for_day(self, day: int) -> DayWeather:
        d = self._dw
        return DayWeather(day, d.temp_c, d.snow_quality, d.wind_kmh, d.lifts_open, d.storm_probability)


#                     day  temp  snowQ  wind  lifts  storm
POWDER = DayWeather(0, -4.0, 0.90, 15.0, True, 0.00)   # both zones open, great
SNOWLESS_COLD = DayWeather(0, -5.0, 0.00, 15.0, True, 0.00)  # cold+dry -> Lower needs cannons
SNOWLESS_WARM = DayWeather(0, 6.0, 0.00, 15.0, True, 0.00)   # warm+dry -> Lower cannons FAIL
MEDIUM = DayWeather(0, -2.0, 0.45, 15.0, True, 0.00)   # mediocre but open — room for ads
FULL_SHUT = DayWeather(0, 8.0, 0.00, 130.0, False, 0.00)  # warm Lower + gale-shut Peak: nothing open


def make(weather: DayWeather, **over) -> GameState:
    cfg = EngineConfig(seed=5, **over)
    return GameState(cfg, FixedWeather(weather), np.random.default_rng(5))


def run_ticks(state: GameState, k: int) -> list:
    events = []
    for _ in range(k):
        events += state.step()
    return events


def run_one_day(state: GameState) -> None:
    for _ in range(DAY_TICKS + 1):  # +1 so _close_day fires
        state.step()


# --- marketing: the expectation ----------------------------------------------
def test_marketing_boosts_arrivals():
    base = make(POWDER)
    promo = make(POWDER, marketing_per_day=8000.0)
    run_ticks(base, DAY_TICKS)
    run_ticks(promo, DAY_TICKS)
    assert promo.day_visitors >= base.day_visitors


def test_marketing_backfires_when_everything_is_shut():
    plain = make(FULL_SHUT)
    promo = make(FULL_SHUT, marketing_per_day=8000.0)
    run_ticks(plain, DAY_TICKS)
    run_ticks(promo, DAY_TICKS)
    # More guests lured into a fully shut resort AND each sours harder.
    assert promo.satisfaction.mean() < plain.satisfaction.mean()


# --- snow cannons: the reality fix (the Lower Slopes are the zone that needs them) ---
def test_cannons_rescue_the_lower_slopes_on_a_cold_dry_day():
    no = make(SNOWLESS_COLD).compute_day_ops(0).zones["lower"]
    assert no.runs_open is False and no.snow_kind == "none"

    yes = make(SNOWLESS_COLD, cannons_owned=True).compute_day_ops(0).zones["lower"]
    assert yes.cannon_ran is True
    assert yes.runs_open is True
    assert yes.snow_kind == "artificial"


def test_cannons_fail_on_the_lower_slopes_when_too_warm():
    lower = make(SNOWLESS_WARM, cannons_owned=True).compute_day_ops(0).zones["lower"]
    assert lower.cannon_ran is False
    assert lower.runs_open is False


def test_cannon_capex_is_charged_upfront():
    s = make(POWDER, cannons_owned=True)
    assert s.cash == EngineConfig().starting_cash - EngineConfig().cannon_capex


# --- review context ----------------------------------------------------------
def test_false_advertising_context_propagates():
    s = make(FULL_SHUT, marketing_per_day=8000.0)
    events = run_ticks(s, DAY_TICKS)
    assert events
    assert all(e.marketing_active for e in events)
    assert all(e.snow_kind == "none" for e in events)


def test_artificial_snow_shows_up_in_reviews():
    s = make(SNOWLESS_COLD, cannons_owned=True)
    events = run_ticks(s, DAY_TICKS)
    assert any(e.snow_kind == "artificial" for e in events)


# --- rebalance: winnable + lively feed ---------------------------------------
def test_good_powder_day_is_profitable():
    s = make(POWDER)
    run_one_day(s)
    assert s.last_day_pnl["profit"] > 0


def test_cannons_make_a_cold_dry_day_profitable_and_beat_closing():
    closed = make(SNOWLESS_COLD)
    fired = make(SNOWLESS_COLD, cannons_owned=True)
    run_one_day(closed)
    run_one_day(fired)
    assert fired.last_day_pnl["profit"] > 0
    assert fired.last_day_pnl["profit"] > closed.last_day_pnl["profit"]


def test_marketing_pays_for_itself_on_a_good_open_day():
    plain = make(MEDIUM)
    promo = make(MEDIUM, marketing_per_day=4000.0)
    run_one_day(plain)
    run_one_day(promo)
    assert promo.last_day_pnl["profit"] > plain.last_day_pnl["profit"]


def test_review_feed_stays_active_on_a_mediocre_day():
    s = make(MEDIUM)
    events = run_ticks(s, DAY_TICKS)
    assert len(events) > 0


# --- determinism with everything on ------------------------------------------
def test_management_is_deterministic():
    def run() -> tuple:
        s = make(SNOWLESS_COLD, cannons_owned=True, marketing_per_day=3000.0)
        for _ in range(120):
            s.step()
        return s.fingerprint()

    assert run() == run()
