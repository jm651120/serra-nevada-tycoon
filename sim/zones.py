"""Multi-lift topology (Phase 6).

The Gold table is a single mid-mountain reading. We derive two distinct ski
zones from it, each with its own micro-climate and lift, so the resort has real
terrain trade-offs:

  - Lower Slopes : warmer (snow melts, often needs cannons) but sheltered from
                   wind, so it rarely wind-closes.
  - High Peak    : colder with better natural snow, but exposed — high winds
                   from the Gold table close it far more often.

Everything here is a pure function of (base weather, config) — no randomness — so
the simulation stays deterministic.
"""
from __future__ import annotations

from dataclasses import dataclass

from config import (
    ARTIFICIAL_TARGET_Q,
    CANNON_MAX_TEMP_C,
    LIFT_WIND_CLOSE_KMH,
    MIN_SKIABLE_Q,
)
from sim.weather import DayWeather


@dataclass(frozen=True)
class Zone:
    key: str
    name: str
    temp_offset_c: float   # vs the Gold mid-mountain reading
    snow_bonus: float      # added to natural snow quality
    wind_factor: float     # multiplies the Gold wind speed at this altitude


# Order matters only for display; logic keys off `.key`.
ZONES: list[Zone] = [
    Zone("lower", "Lower Slopes", +0.8, -0.10, 0.70),  # warmer, snow-poorer, sheltered
    Zone("peak",  "High Peak",    -5.0, +0.20, 1.40),  # cold, snowy, exposed
]
ZONE_KEYS = [z.key for z in ZONES]


@dataclass
class ZoneOps:
    key: str
    name: str
    temp_c: float
    natural_snow: float
    effective_snow: float   # after cannons
    wind_kmh: float
    runs_open: bool         # unlocked AND wind ok AND skiable snow
    cannon_ran: bool
    snow_kind: str          # "natural" | "artificial" | "none" | "locked"
    unlocked: bool = True    # has the player built this zone's lift?


def zone_ops(base: DayWeather, zone: Zone, cannons_owned: bool, unlocked: bool = True) -> ZoneOps:
    temp = base.temp_c + zone.temp_offset_c
    natural = min(1.0, max(0.0, base.snow_quality + zone.snow_bonus))
    wind = base.wind_kmh * zone.wind_factor

    if not unlocked:
        # Not built yet: show conditions for the build decision, but it cannot operate.
        return ZoneOps(
            key=zone.key, name=zone.name, temp_c=round(temp, 1),
            natural_snow=round(natural, 3), effective_snow=round(natural, 3),
            wind_kmh=round(wind, 1), runs_open=False, cannon_ran=False,
            snow_kind="locked", unlocked=False,
        )

    cannon_ran = bool(cannons_owned and temp <= CANNON_MAX_TEMP_C and natural < ARTIFICIAL_TARGET_Q)
    effective = max(natural, ARTIFICIAL_TARGET_Q) if cannon_ran else natural
    wind_open = wind < LIFT_WIND_CLOSE_KMH
    runs_open = bool(wind_open and effective >= MIN_SKIABLE_Q)

    if cannon_ran:
        snow_kind = "artificial"
    elif effective >= MIN_SKIABLE_Q:
        snow_kind = "natural"
    else:
        snow_kind = "none"

    return ZoneOps(
        key=zone.key,
        name=zone.name,
        temp_c=round(temp, 1),
        natural_snow=round(natural, 3),
        effective_snow=round(effective, 3),
        wind_kmh=round(wind, 1),
        runs_open=runs_open,
        cannon_ran=cannon_ran,
        snow_kind=snow_kind,
        unlocked=True,
    )


def all_zone_ops(base: DayWeather, cannons_owned: bool, unlocked: dict[str, bool] | None = None) -> dict[str, ZoneOps]:
    unlocked = unlocked or {}
    return {z.key: zone_ops(base, z, cannons_owned, unlocked.get(z.key, True)) for z in ZONES}
