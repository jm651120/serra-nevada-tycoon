"""Ingestion CLI: Bronze -> Silver -> Gold.

  python -m pipeline.ingest                         # real fetch, default season
  python -m pipeline.ingest --start 2024-01-01 --end 2024-03-31
  python -m pipeline.ingest --offline               # no network (synthetic sample)
  python -m pipeline.ingest --db data/serra_nevada.db

Falls back to the offline sample automatically if the network fetch fails, so it
always leaves a populated DB (it tells you which path it took).
"""
from __future__ import annotations

import argparse
import sys
from urllib.error import URLError

from pipeline import bronze, gold, silver
from pipeline.config import DEFAULT_DB
from pipeline.db import connect, init_schema


def run(start: str, end: str, db_path: str, offline: bool, insecure: bool = False, reset: bool = False) -> None:
    conn = connect(db_path)
    init_schema(conn)

    if reset:
        # Avoid mixing sources/ranges: rebuild the DB from this single fetch.
        for table in ("weather_gold_daily", "weather_silver_hourly", "weather_bronze"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
        print("  (reset: cleared bronze/silver/gold before ingest)")

    if insecure and not offline:
        print("  ! TLS verification DISABLED (--insecure): trusting the public Open-Meteo host")

    used_offline = offline
    try:
        bronze_id = bronze.ingest_bronze(conn, start, end, offline=offline, insecure=insecure)
    except (URLError, TimeoutError, OSError) as exc:
        if offline:
            raise
        hint = "" if insecure else " — try --insecure, or `pip install -U certifi`"
        print(f"  ! network fetch failed ({exc}); falling back to --offline sample{hint}")
        used_offline = True
        bronze_id = bronze.ingest_bronze(conn, start, end, offline=True)

    n_silver = silver.build_silver(conn)
    n_gold = gold.build_gold(conn)
    conn.commit()

    print("=" * 60)
    print("Weather pipeline — ingest complete")
    print(f"  source       : {'offline sample' if used_offline else 'Open-Meteo (live)'}")
    print(f"  range        : {start} .. {end}")
    print(f"  db           : {db_path}")
    print(f"  bronze row   : id={bronze_id}")
    print(f"  silver hours : {n_silver}")
    print(f"  gold days    : {n_gold}")
    print("-" * 60)
    sample = conn.execute(
        """SELECT date, temp_min_c, temp_max_c, snowfall_cm, snow_depth_cm,
                  wind_max_kmh, storm_probability, snow_quality, lifts_open
           FROM weather_gold_daily ORDER BY day_index LIMIT 5"""
    ).fetchall()
    print("  first gold days:")
    for r in sample:
        print(
            f"   {r['date']}  T[{r['temp_min_c']:+.0f}..{r['temp_max_c']:+.0f}]°C "
            f"snow+{r['snowfall_cm']:.0f}cm base{r['snow_depth_cm']:.0f}cm "
            f"wind{r['wind_max_kmh']:.0f} storm{r['storm_probability']:.2f} "
            f"q{r['snow_quality']:.2f} lifts={'open' if r['lifts_open'] else 'CLOSED'}"
        )
    print("=" * 60)
    conn.close()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Serra Nevada weather pipeline (Bronze/Silver/Gold)")
    p.add_argument("--start", default="2024-01-01", help="YYYY-MM-DD")
    p.add_argument("--end", default="2024-03-31", help="YYYY-MM-DD")
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("--offline", action="store_true", help="use the synthetic sample instead of the network")
    p.add_argument("--insecure", action="store_true",
                   help="skip TLS verification (opt-in; for the expired-CA case on a trusted public host)")
    p.add_argument("--reset", action="store_true",
                   help="clear all layers before ingest (rebuild from this single fetch)")
    return p.parse_args()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    args = parse_args()
    run(args.start, args.end, args.db, args.offline, args.insecure, args.reset)
