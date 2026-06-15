"""Phase 2 gates: the Medallion pipeline + the gold-backed weather integration.

All offline (no network): the Bronze layer is populated from the API-shaped
sample so the exact same Silver/Gold code path runs as in production.
"""
from __future__ import annotations

import json

import numpy as np

from config import EngineConfig
from pipeline import bronze, gold, silver
from pipeline.db import connect, init_schema
from pipeline.provider import GoldWeatherProvider, make_weather_provider
from pipeline.sample import sample_open_meteo_response
from sim.state import GameState

START, END, DAYS = "2024-01-01", "2024-01-07", 7


def _populate(db_path: str) -> tuple[int, int, int]:
    conn = connect(db_path)
    init_schema(conn)
    bronze_id = bronze.ingest_bronze(conn, START, END, offline=True)
    n_silver = silver.build_silver(conn)
    n_gold = gold.build_gold(conn)
    conn.commit()
    conn.close()
    return bronze_id, n_silver, n_gold


def test_medallion_end_to_end(tmp_path):
    db = str(tmp_path / "w.db")
    _, n_silver, n_gold = _populate(db)

    assert n_silver == DAYS * 24
    assert n_gold == DAYS

    conn = connect(db)
    # Bronze holds the raw payload verbatim (parses, has the hourly block).
    raw = conn.execute("SELECT raw_json FROM weather_bronze").fetchone()["raw_json"]
    assert "hourly" in json.loads(raw)

    rows = conn.execute("SELECT * FROM weather_gold_daily ORDER BY day_index").fetchall()
    conn.close()

    assert [r["day_index"] for r in rows] == list(range(DAYS))
    for r in rows:
        assert r["temp_min_c"] <= r["temp_mean_c"] <= r["temp_max_c"]
        assert 0.0 <= r["snow_quality"] <= 1.0
        assert 0.0 <= r["storm_probability"] <= 1.0
        assert r["lifts_open"] in (0, 1)


def test_units_normalized_metres_to_cm(tmp_path):
    db = str(tmp_path / "w.db")
    _populate(db)

    sample = sample_open_meteo_response(START, END)
    ts = sample["hourly"]["time"][10]
    depth_m = sample["hourly"]["snow_depth"][10]  # raw is metres

    conn = connect(db)
    row = conn.execute("SELECT snow_depth_cm FROM weather_silver_hourly WHERE ts = ?", (ts,)).fetchone()
    conn.close()

    assert abs(row["snow_depth_cm"] - depth_m * 100.0) < 1e-6


def test_missing_values_imputed(tmp_path):
    db = str(tmp_path / "w.db")
    _populate(db)

    conn = connect(db)
    nulls = conn.execute("SELECT COUNT(*) FROM weather_silver_hourly WHERE temperature_c IS NULL").fetchone()[0]
    imputed = conn.execute("SELECT COUNT(*) FROM weather_silver_hourly WHERE is_imputed = 1").fetchone()[0]
    conn.close()

    assert nulls == 0          # gaps were filled, not left null
    assert imputed > 0         # the injected gaps were flagged


def test_gold_provider_deterministic_and_wraps(tmp_path):
    db = str(tmp_path / "w.db")
    _populate(db)

    p = GoldWeatherProvider(db)
    assert p.n_days == DAYS

    a, b = p.for_day(0), p.for_day(0)
    assert (a.temp_c, a.snow_quality, a.wind_kmh, a.lifts_open) == (b.temp_c, b.snow_quality, b.wind_kmh, b.lifts_open)

    # Season loops once the sim outruns the ingested range.
    wrapped = p.for_day(DAYS)
    first = p.for_day(0)
    assert (wrapped.temp_c, wrapped.snow_quality, wrapped.wind_kmh) == (first.temp_c, first.snow_quality, first.wind_kmh)


def test_auto_factory_prefers_gold_when_populated(tmp_path):
    db = str(tmp_path / "w.db")
    # Empty DB -> auto falls back to synthetic.
    assert make_weather_provider("auto", db, seed=1).label == "synthetic (seeded)"
    _populate(db)
    # Populated -> auto uses gold.
    assert isinstance(make_weather_provider("auto", db, seed=1), GoldWeatherProvider)


def test_sim_stays_deterministic_on_gold(tmp_path):
    """The integration requirement: swapping in real-data-backed weather must
    not break the sim's determinism."""
    db = str(tmp_path / "w.db")
    _populate(db)

    def run() -> tuple:
        cfg = EngineConfig(seed=99, n_agents=40)
        state = GameState(cfg, GoldWeatherProvider(db), np.random.default_rng(99))
        for _ in range(150):
            state.step()
        return state.fingerprint()

    assert run() == run()
