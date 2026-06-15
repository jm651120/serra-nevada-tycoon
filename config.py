"""Global constants and the engine configuration."""
from __future__ import annotations

from dataclasses import dataclass

# --- Sim-time mapping ---------------------------------------------------------
TICK_MINUTES = 15
OPERATING_HOURS = 8
DAY_TICKS = OPERATING_HOURS * 60 // TICK_MINUTES  # 32 ticks per game-day

# --- Satisfaction model -------------------------------------------------------
SATISFACTION_START = 55.0
LOW_THRESHOLD = 40.0   # below this, a guest is unhappy enough to post
HIGH_THRESHOLD = 70.0  # above this, a guest is delighted enough to post
LEAVE_THRESHOLD = 15.0  # a present guest this miserable leaves early

# --- Operations / weather -----------------------------------------------------
LIFT_WIND_CLOSE_KMH = 60.0   # a lift closes when its zone wind reaches this

# --- Snow cannons + marketing -------------------------------------------------
MIN_SKIABLE_Q = 0.20         # below this snow quality, the runs are unskiable / shut
SNOW_TERRIBLE_Q = 0.25       # at/below this, marketed guests feel let down
ARTIFICIAL_TARGET_Q = 0.65   # quality cannons manufacture
CANNON_MAX_TEMP_C = 1.5      # cannons make snow at/below this temp (a little above freezing)
MARKETING_SATURATION = 8000.0  # € of daily spend that saturates the effect (scaled for the bigger resort)
MARKETING_MAX_BOOST = 0.40   # max added arrival appeal at full marketing
EXPECTATION_MULTIPLIER = 2.0  # let-down marketed guests sour up to this much faster


@dataclass
class EngineConfig:
    seed: int = 42
    # Phase 6 scale stress-test. The Tier-0 sim is vectorized NumPy, so 500
    # agents is cheap; LLM reviews stay capped by max_reviews_per_day.
    n_agents: int = 500
    tick_interval: float = 0.1
    request_queue_size: int = 16
    n_workers: int = 4
    max_reviews_per_day: int = 16     # hard LLM budget (cost control)
    total_ticks: int | None = None

    # --- pricing + operating economy (scaled ~for 500-cap, two-zone resort) ---
    lift_price: float = 40.0
    starting_cash: float = 250_000.0
    daily_fixed_cost: float = 4_000.0   # staff + utilities for the whole resort
    lift_operating_cost: float = 2_000.0  # PER OPEN ZONE
    standby_cost_fraction: float = 0.4  # closed-zone lift cost as a fraction of operating
    closed_fixed_fraction: float = 0.5  # a fully shut resort idles at half fixed cost
    food_rate_per_tick: float = 0.9     # scales ancillary (bar/food) spend per guest/tick

    # --- management tools ---
    marketing_per_day: float = 0.0      # daily ad spend — the "expectation" lever
    cannons_owned: bool = False         # capital investment unlocking snowmaking
    cannon_capex: float = 20_000.0      # one-time purchase, paid at game start
    cannon_daily_cost: float = 1_000.0  # operating cost PER ZONE the cannons run

    # --- infrastructure (Phase 7) ---
    peak_unlocked: bool = False         # start with ONLY the Lower Slopes built
    peak_build_cost: float = 50_000.0   # capital to build the High Peak lift
