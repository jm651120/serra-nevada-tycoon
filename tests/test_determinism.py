"""Criterion (b): same seed + same weather -> identical sim trajectory.

The sim is tested in isolation (no async, no LLM): review *text* may vary run
to run, but authoritative game state must be byte-identical.
"""
from __future__ import annotations

import numpy as np

from config import EngineConfig
from sim.state import GameState
from sim.weather import WeatherModel


def _run(seed: int, ticks: int) -> tuple:
    cfg = EngineConfig(seed=seed, n_agents=40)
    state = GameState(cfg, WeatherModel(seed), np.random.default_rng(seed))
    for _ in range(ticks):
        state.step()
    return state.fingerprint()


def test_same_seed_identical_trajectory():
    assert _run(123, 200) == _run(123, 200)


def test_different_seed_diverges():
    assert _run(123, 200) != _run(124, 200)


def test_weather_independent_of_access_order():
    w = WeatherModel(7)
    forward = [w.for_day(d).snow_quality for d in range(10)]
    backward = [w.for_day(d).snow_quality for d in reversed(range(10))]
    assert forward == list(reversed(backward))
