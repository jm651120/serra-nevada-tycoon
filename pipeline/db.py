"""SQLite connection + Medallion schema (Bronze / Silver / Gold)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

_SCHEMA = """
-- BRONZE: raw API responses, stored exactly as received (one row per fetch).
CREATE TABLE IF NOT EXISTS weather_bronze (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT    NOT NULL,
    latitude    REAL,
    longitude   REAL,
    elevation   REAL,
    start_date  TEXT,
    end_date    TEXT,
    fetched_at  TEXT    NOT NULL,
    request_url TEXT,
    raw_json    TEXT    NOT NULL
);

-- SILVER: cleaned, unit-normalized hourly observations (one row per hour).
CREATE TABLE IF NOT EXISTS weather_silver_hourly (
    ts               TEXT PRIMARY KEY,   -- ISO local hour, e.g. 2024-01-01T13:00
    temperature_c    REAL,
    snowfall_cm      REAL,
    snow_depth_cm    REAL,               -- normalized from metres -> cm
    wind_speed_kmh   REAL,
    precipitation_mm REAL,
    is_imputed       INTEGER NOT NULL DEFAULT 0,
    source_bronze_id INTEGER
);

-- GOLD: daily aggregates shaped for the game loop (one row per game-day).
CREATE TABLE IF NOT EXISTS weather_gold_daily (
    date              TEXT PRIMARY KEY,   -- YYYY-MM-DD
    day_index         INTEGER NOT NULL UNIQUE,  -- 0-based ordinal; the sim's "day"
    temp_max_c        REAL,
    temp_min_c        REAL,
    temp_mean_c       REAL,
    snowfall_cm       REAL,               -- daily snow accumulation
    snow_depth_cm     REAL,               -- daily max base depth
    wind_max_kmh      REAL,
    wind_mean_kmh     REAL,
    precip_mm         REAL,
    storm_probability REAL,               -- 0..1 derived
    snow_quality      REAL,               -- 0..1 game field
    lifts_open        INTEGER,            -- 0/1 game field
    temp_c            REAL                -- representative game temp (= mean)
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.commit()


def gold_row_count(db_path: str | Path) -> int:
    """0 if the DB or table is missing — used by the provider factory."""
    path = Path(db_path)
    if not path.exists():
        return 0
    try:
        conn = sqlite3.connect(str(path))
        try:
            cur = conn.execute("SELECT COUNT(*) FROM weather_gold_daily")
            return int(cur.fetchone()[0])
        finally:
            conn.close()
    except sqlite3.Error:
        return 0
