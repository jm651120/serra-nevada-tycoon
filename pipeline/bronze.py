"""Bronze layer: fetch raw weather data and store it verbatim.

No parsing, no cleaning — the raw response body goes into the DB exactly as
received, with provenance metadata. This is the immutable landing zone.
"""
from __future__ import annotations

import json
import sqlite3
import ssl
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pipeline.config import (
    ARCHIVE_URL,
    ELEVATION_M,
    HOURLY_VARS,
    SERRA_NEVADA_LAT,
    SERRA_NEVADA_LON,
)
from pipeline.sample import sample_open_meteo_response


def build_url(lat: float, lon: float, start: str, end: str, elevation: float) -> str:
    params = {
        "latitude": lat,
        "longitude": lon,
        "elevation": elevation,
        "start_date": start,
        "end_date": end,
        "hourly": ",".join(HOURLY_VARS),
        "timezone": "Europe/Madrid",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
    }
    return f"{ARCHIVE_URL}?{urlencode(params)}"


def _ssl_context(insecure: bool = False) -> ssl.SSLContext:
    """TLS context for the fetch.

    Default: verify against certifi's current CA bundle if installed (this is the
    real fix for the 'certificate has expired' error — the system trust store is
    stale, not Open-Meteo). Falls back to the system default if certifi is
    missing.

    insecure=True: skip verification entirely. Acceptable here because this is a
    read-only GET to a fixed, public host — but it is opt-in, never the default.
    """
    if insecure:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch_open_meteo(
    lat: float,
    lon: float,
    start: str,
    end: str,
    elevation: float,
    timeout: float = 60.0,
    insecure: bool = False,
) -> tuple[str, str]:
    url = build_url(lat, lon, start, end, elevation)
    req = Request(url, headers={"User-Agent": "serra-nevada-tycoon/1.0"})
    ctx = _ssl_context(insecure)
    with urlopen(req, timeout=timeout, context=ctx) as resp:  # noqa: S310 - fixed, trusted host
        return url, resp.read().decode("utf-8")


def store_raw(
    conn: sqlite3.Connection,
    source: str,
    lat: float,
    lon: float,
    elevation: float,
    start: str,
    end: str,
    url: str,
    raw_json: str,
) -> int:
    cur = conn.execute(
        """INSERT INTO weather_bronze
           (source, latitude, longitude, elevation, start_date, end_date, fetched_at, request_url, raw_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (source, lat, lon, elevation, start, end, datetime.now(timezone.utc).isoformat(), url, raw_json),
    )
    conn.commit()
    return int(cur.lastrowid)


def ingest_bronze(
    conn: sqlite3.Connection, start: str, end: str, offline: bool = False, insecure: bool = False
) -> int:
    """Fetch (or generate offline) the raw payload and land it in Bronze.
    Returns the new bronze row id."""
    if offline:
        payload = sample_open_meteo_response(start, end)
        return store_raw(
            conn,
            source="open-meteo-archive (offline sample)",
            lat=payload["latitude"],
            lon=payload["longitude"],
            elevation=payload["elevation"],
            start=start,
            end=end,
            url="offline://sample",
            raw_json=json.dumps(payload),
        )

    url, raw = fetch_open_meteo(
        SERRA_NEVADA_LAT, SERRA_NEVADA_LON, start, end, ELEVATION_M, insecure=insecure
    )
    return store_raw(
        conn,
        source="open-meteo-archive",
        lat=SERRA_NEVADA_LAT,
        lon=SERRA_NEVADA_LON,
        elevation=ELEVATION_M,
        start=start,
        end=end,
        url=url,
        raw_json=raw,
    )
