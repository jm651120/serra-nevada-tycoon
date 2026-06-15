"""Pipeline configuration: location, source, DB path, and derivation thresholds.

Source: Open-Meteo Historical Weather API (ERA5 reanalysis) — keyless and free.
AEMET OpenData is the authoritative Spanish alternative but needs an API key and
a two-step fetch; the Bronze layer can hold its raw payloads too, unchanged.
"""
from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = PROJECT_ROOT / "data" / "serra_nevada.db"

# Pradollano / Serra Nevada ski area, mid-mountain.
SERRA_NEVADA_LAT = 37.096
SERRA_NEVADA_LON = -3.399
ELEVATION_M = 2100.0

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_VARS = ["temperature_2m", "snowfall", "snow_depth", "wind_speed_10m", "precipitation"]

# Operational threshold shared with the sim: high wind closes the lifts.
LIFT_WIND_CLOSE_KMH = 60.0
