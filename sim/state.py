"""Authoritative game state + the deterministic tick (Phase 6: multi-zone + scale).

The single writer of game state. `step()` is pure vectorized NumPy — seeded and
reproducible — and NEVER awaits the LLM. Built to run hundreds of agents inside
the 100 ms tick.

Topology (sim/zones.py): the resort has two zones derived from the single Gold
reading — the warm, sheltered **Lower Slopes** and the cold, exposed **High Peak**.
Each has its own snow, wind closure, and cannon behaviour.

Persona/zone coupling:
  * Experts (high skill) prefer the High Peak; they rage when it is wind-shut,
    even if they settle for the Lower Slopes.
  * Beginners / budget / families are happy on the Lower Slopes and don't care
    about the Peak at all.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from config import (
    ARTIFICIAL_TARGET_Q,
    DAY_TICKS,
    EXPECTATION_MULTIPLIER,
    HIGH_THRESHOLD,
    LEAVE_THRESHOLD,
    LOW_THRESHOLD,
    MARKETING_MAX_BOOST,
    MARKETING_SATURATION,
    SATISFACTION_START,
    SNOW_TERRIBLE_Q,
    EngineConfig,
)
from sim.events import ReviewRequested
from sim.personas import PERSONAS, persona_arrays
from sim.weather import DayWeather, WeatherProvider
from sim.zones import ZoneOps, all_zone_ops

PEAK_PREF_SKILL = 0.6  # agents above this skill prefer the High Peak


@dataclass
class DayOps:
    weather: DayWeather
    zones: dict[str, ZoneOps]
    marketing_active: bool
    marketing_intensity: float

    @property
    def any_open(self) -> bool:
        return any(z.runs_open for z in self.zones.values())


class GameState:
    def __init__(self, config: EngineConfig, weather: WeatherProvider, rng: np.random.Generator):
        self.cfg = config
        self.weather = weather
        self.rng = rng

        n = config.n_agents
        self.persona_id = rng.integers(0, len(PERSONAS), size=n)
        self.pa = persona_arrays()
        self.prefers_peak = self.pa["skill"][self.persona_id] >= PEAK_PREF_SKILL  # experts

        # Per-guest daily state.
        self.satisfaction = np.full(n, SATISFACTION_START, dtype=np.float64)
        self.present = np.zeros(n, dtype=bool)
        self.visited_today = np.zeros(n, dtype=bool)
        self.bought_pass = np.zeros(n, dtype=bool)
        self.spent_today = np.zeros(n, dtype=np.float64)
        self.has_posted = np.zeros(n, dtype=bool)
        self.ski_zone = np.full(n, -1, dtype=np.int8)  # -1 none, 0 lower, 1 peak

        # Resort economy.
        self.cash = float(config.starting_cash)
        if config.cannons_owned:
            self.cash = round(self.cash - config.cannon_capex, 2)
        self.lift_price = config.lift_price
        self.peak_unlocked = bool(config.peak_unlocked)  # start with only the Lower Slopes built
        self.day_revenue = 0.0
        self.day_passes = 0
        self.day_visitors = 0
        self.last_day_pnl: dict | None = None

        self.tick_count = 0
        self._ops: DayOps | None = None
        self._weather_str = ""

    @property
    def game_day(self) -> int:
        return self.tick_count // DAY_TICKS

    @property
    def tick_of_day(self) -> int:
        return self.tick_count % DAY_TICKS

    # --- operating conditions (pure) -----------------------------------------
    def compute_day_ops(self, day: int) -> DayOps:
        w = self.weather.for_day(day)
        zones = all_zone_ops(w, self.cfg.cannons_owned, {"lower": True, "peak": self.peak_unlocked})
        m_active = self.cfg.marketing_per_day > 0.0
        m_int = float(np.clip(self.cfg.marketing_per_day / MARKETING_SATURATION, 0.0, 1.0))
        return DayOps(w, zones, m_active, m_int)

    # --- the tick -------------------------------------------------------------
    def step(self) -> list[ReviewRequested]:
        day = self.game_day
        if self.tick_of_day == 0:
            if self.tick_count > 0:
                self._close_day(day - 1)
            self._open_day(day)
        events = self._run_day_tick(day)
        self.tick_count += 1
        return events

    # --- day boundaries -------------------------------------------------------
    def _open_day(self, day: int) -> None:
        ops = self.compute_day_ops(day)
        self._ops = ops
        w = ops.weather
        L, P = ops.zones["lower"], ops.zones["peak"]
        n = self.cfg.n_agents
        price_sens = self.pa["price_sensitivity"][self.persona_id]

        self.satisfaction[:] = SATISFACTION_START
        self.has_posted[:] = False
        self.bought_pass[:] = False
        self.spent_today[:] = 0.0

        L_open, P_open = L.runs_open, P.runs_open
        pref_peak = self.prefers_peak
        price_norm = (self.lift_price - 35.0) / 30.0

        # Which zone each guest skis (experts fall back to Lower; lower-prefs only ski Lower).
        self.ski_zone = np.where(
            pref_peak,
            np.where(P_open, 1, np.where(L_open, 0, -1)),
            np.where(L_open, 0, -1),
        ).astype(np.int8)
        can_ski = self.ski_zone != -1
        peak_denied = pref_peak & self.peak_unlocked & (not P_open)  # built but wind-shut -> rage
        no_peak = pref_peak & (not self.peak_unlocked)               # never built -> mild deterrent

        pref_snow = np.where(pref_peak, P.effective_snow, L.effective_snow)
        closed_pen = np.where(
            ~can_ski, 0.45, np.where(peak_denied, 0.20, np.where(no_peak, 0.12, 0.0))
        )

        base_demand = 0.55 + MARKETING_MAX_BOOST * ops.marketing_intensity
        appeal = (
            base_demand
            + 0.45 * (pref_snow - 0.5)
            - closed_pen
            - 0.35 * w.storm_probability
            - 0.60 * price_sens * max(0.0, price_norm)
        )
        appeal = np.clip(appeal, 0.03, 0.97)
        self.present = self.rng.random(n) < appeal
        self.visited_today = self.present.copy()
        self.day_visitors = int(self.present.sum())

        if ops.any_open:
            buy_prob = np.clip(0.95 - 1.0 * price_sens * max(0.0, price_norm), 0.05, 0.98)
            bought = self.present & can_ski & (self.rng.random(n) < buy_prob)
        else:
            bought = np.zeros(n, dtype=bool)
        self.bought_pass = bought
        self.day_passes = int(bought.sum())
        self.day_revenue = self.day_passes * self.lift_price

        def tag(z: ZoneOps) -> str:
            return ("open/" + z.snow_kind) if z.runs_open else ("wind-shut" if z.wind_kmh >= 60 else "shut")

        self._weather_str = f"Peak {tag(P)}, Lower {tag(L)} ({w.temp_c:.0f}°C base)"

    def _close_day(self, prev_day: int) -> None:
        ops = self._ops
        assert ops is not None
        cfg = self.cfg
        lift_cost = sum(
            (cfg.lift_operating_cost if z.runs_open else cfg.lift_operating_cost * cfg.standby_cost_fraction)
            for z in ops.zones.values()
            if z.unlocked  # a locked (un-built) zone has no lift to run
        )
        cannon_cost = sum(cfg.cannon_daily_cost for z in ops.zones.values() if z.cannon_ran)
        fixed = cfg.daily_fixed_cost if ops.any_open else cfg.daily_fixed_cost * cfg.closed_fixed_fraction
        marketing = cfg.marketing_per_day

        revenue = round(self.day_revenue, 2)
        costs = round(fixed + lift_cost + cannon_cost + marketing, 2)
        profit = round(revenue - costs, 2)
        self.cash = round(self.cash + profit, 2)
        self.last_day_pnl = {
            "day": int(prev_day),
            "visitors": int(self.day_visitors),
            "passes": int(self.day_passes),
            "revenue": revenue,
            "costs": costs,
            "profit": profit,
            "cash": self.cash,
            "marketing": round(marketing, 2),
            "cannon_cost": round(cannon_cost, 2),
            "cannon_ran": any(z.cannon_ran for z in ops.zones.values()),
            "open_zones": sum(z.runs_open for z in ops.zones.values()),
            "zones": {k: {"runs_open": z.runs_open, "snow_kind": z.snow_kind} for k, z in ops.zones.items()},
        }

    def force_close_day(self) -> None:
        self._close_day(self.game_day)

    def build_peak(self) -> bool:
        """Spend capital to build the High Peak lift, unlocking the zone."""
        if self.peak_unlocked or self.cash < self.cfg.peak_build_cost:
            return False
        self.cash = round(self.cash - self.cfg.peak_build_cost, 2)
        self.peak_unlocked = True
        # Recompute today's ops so the new lift opens immediately (not next day).
        if self._ops is not None:
            self._ops = self.compute_day_ops(self.game_day)
            L, P = self._ops.zones["lower"], self._ops.zones["peak"]
            self.ski_zone = np.where(
                self.prefers_peak,
                np.where(P.runs_open, 1, np.where(L.runs_open, 0, -1)),
                np.where(L.runs_open, 0, -1),
            ).astype(np.int8)
        return True

    # --- save / load ----------------------------------------------------------
    def snapshot_state(self) -> dict:
        return {
            "tick_count": int(self.tick_count),
            "cash": float(self.cash),
            "lift_price": float(self.lift_price),
            "day_revenue": float(self.day_revenue),
            "day_passes": int(self.day_passes),
            "day_visitors": int(self.day_visitors),
            "peak_unlocked": bool(self.peak_unlocked),
            "last_day_pnl": self.last_day_pnl,
            "weather_str": self._weather_str,
            "rng_state": self.rng.bit_generator.state,
            "arrays": {
                "persona_id": self.persona_id.tolist(),
                "prefers_peak": self.prefers_peak.tolist(),
                "satisfaction": self.satisfaction.tolist(),
                "present": self.present.tolist(),
                "visited_today": self.visited_today.tolist(),
                "bought_pass": self.bought_pass.tolist(),
                "spent_today": self.spent_today.tolist(),
                "has_posted": self.has_posted.tolist(),
                "ski_zone": self.ski_zone.tolist(),
            },
        }

    def restore_state(self, d: dict) -> None:
        self.tick_count = int(d["tick_count"])
        self.cash = float(d["cash"])
        self.lift_price = float(d["lift_price"])
        self.day_revenue = float(d["day_revenue"])
        self.day_passes = int(d["day_passes"])
        self.day_visitors = int(d["day_visitors"])
        self.peak_unlocked = bool(d["peak_unlocked"])
        self.last_day_pnl = d["last_day_pnl"]
        a = d["arrays"]
        self.persona_id = np.asarray(a["persona_id"], dtype=np.int64)
        self.prefers_peak = np.asarray(a["prefers_peak"], dtype=bool)
        self.satisfaction = np.asarray(a["satisfaction"], dtype=np.float64)
        self.present = np.asarray(a["present"], dtype=bool)
        self.visited_today = np.asarray(a["visited_today"], dtype=bool)
        self.bought_pass = np.asarray(a["bought_pass"], dtype=bool)
        self.spent_today = np.asarray(a["spent_today"], dtype=np.float64)
        self.has_posted = np.asarray(a["has_posted"], dtype=bool)
        self.ski_zone = np.asarray(a["ski_zone"], dtype=np.int8)
        self.rng.bit_generator.state = d["rng_state"]
        # Recompute the current day's ops so a mid-day load can continue cleanly.
        self._ops = self.compute_day_ops(self.game_day)
        self._weather_str = d.get("weather_str", "")

    # --- within-day economy + experience -------------------------------------
    def _run_day_tick(self, day: int) -> list[ReviewRequested]:
        ops = self._ops
        assert ops is not None
        w = ops.weather
        L, P = ops.zones["lower"], ops.zones["peak"]
        n = self.cfg.n_agents

        price_sens = self.pa["price_sensitivity"][self.persona_id]
        cold_tol = self.pa["cold_tolerance"][self.persona_id]
        skill = self.pa["skill"][self.persona_id]
        patience = self.pa["patience"][self.persona_id]
        post_prop = self.pa["post_propensity"][self.persona_id]
        spend_aff = self.pa["spend_affinity"][self.persona_id]

        sz = self.ski_zone
        skiing = sz != -1
        pref_peak = self.prefers_peak
        peak_denied = pref_peak & self.peak_unlocked & (not P.runs_open)  # rage only at a built-but-shut Peak

        # Conditions of the zone each guest actually skis.
        joy_snow = np.select([sz == 1, sz == 0], [P.effective_snow, L.effective_snow], default=0.0)
        zone_temp = np.select([sz == 1, sz == 0], [P.temp_c, L.temp_c], default=w.temp_c)
        ski_cannon = np.select([sz == 1, sz == 0], [P.cannon_ran, L.cannon_ran], default=False).astype(bool)

        price_norm = (self.lift_price - 35.0) / 30.0
        if price_norm <= -0.15:
            price_level = "discount"
        elif price_norm >= 0.15:
            price_level = "premium"
        else:
            price_level = "standard"

        snow_joy = (0.4 + 0.6 * skill) * joy_snow * 6.0 * skiing
        settling = pref_peak & (sz == 0)  # expert bored on the easy slopes
        snow_joy = np.where(settling, snow_joy * 0.5, snow_joy)

        peak_pain = peak_denied.astype(float) * skill * 4.0          # experts furious the Peak is shut
        closure_pain = (~skiing).astype(float) * ((1.0 - patience) * 8.0 + 4.0)
        price_pain = price_sens * max(0.0, price_norm) * 6.0
        cold_pain = (1.0 - cold_tol) * np.maximum(0.0, -zone_temp) * 0.15
        warm_pain = np.maximum(0.0, zone_temp - 4.0) * 0.40
        no_ski_pain = (skiing & ~self.bought_pass).astype(float) * 5.0

        let_down = (~skiing) | peak_denied | (skiing & (joy_snow < SNOW_TERRIBLE_Q))
        hype_pain = (ops.marketing_intensity * 8.0) * let_down.astype(float) if ops.marketing_active else np.zeros(n)

        noise = self.rng.normal(0.0, 0.8, size=n)
        delta = snow_joy - price_pain - cold_pain - closure_pain - warm_pain - no_ski_pain - peak_pain - hype_pain + noise

        if ops.marketing_active:
            factor = 1.0 + (EXPECTATION_MULTIPLIER - 1.0) * ops.marketing_intensity
            delta = delta + np.minimum(delta, 0.0) * np.where(let_down, factor - 1.0, 0.0)

        new_sat = np.clip(self.satisfaction + delta, 0.0, 100.0)
        self.satisfaction = np.where(self.present, new_sat, self.satisfaction)

        spend = (
            self.present.astype(float)
            * spend_aff
            * self.cfg.food_rate_per_tick
            * (0.4 + 0.6 * self.satisfaction / 100.0)
        )
        self.spent_today += spend
        self.day_revenue += float(spend.sum())

        leaving = self.present & (self.satisfaction < LEAVE_THRESHOLD)
        self.present = self.present & ~leaving

        # --- review requests (zone-aware reasons) -----------------------------
        zeros = np.zeros(n)
        joy = np.broadcast_to(snow_joy, (n,)).astype(float)
        powder_peak = np.where(skiing & ~ski_cannon & (sz == 1), joy, 0.0)
        runs_lower = np.where(skiing & ~ski_cannon & (sz == 0), joy, 0.0)
        manmade = np.where(skiing & ski_cannon, joy, 0.0)
        contributions = {
            "fresh powder up on the High Peak":  powder_peak,
            "cruisy runs on the Lower Slopes":   runs_lower,
            "surprisingly good man-made snow":   manmade,
            "the High Peak wind-shut again":     -np.broadcast_to(peak_pain, (n,)).astype(float),
            "the whole resort shut down":        -np.where(~skiing, closure_pain, 0.0),
            "the hype not matching reality":     -np.broadcast_to(hype_pain, (n,)).astype(float),
            "overpriced lift passes":            -np.full(n, price_pain),
            "ticket prices too steep to ski":    -np.broadcast_to(no_ski_pain, (n,)).astype(float),
            "the brutal cold":                   -np.broadcast_to(cold_pain, (n,)).astype(float),
            "warm, slushy snow":                 -np.broadcast_to(warm_pain, (n,)).astype(float),
        }
        labels = list(contributions)
        mat = np.stack([contributions[k] for k in labels], axis=1)  # (n, k); + good / - bad

        opinionated = (self.satisfaction < LOW_THRESHOLD) | (self.satisfaction > HIGH_THRESHOLD)
        roll = self.rng.random(n)
        wants_post = opinionated & self.visited_today & ~self.has_posted & (roll < post_prop * 0.7)

        events: list[ReviewRequested] = []
        for i in np.nonzero(wants_post)[0]:
            i = int(i)
            self.has_posted[i] = True
            happy = self.satisfaction[i] > HIGH_THRESHOLD
            driver = int(np.argmax(mat[i])) if happy else int(np.argmin(mat[i]))
            p = PERSONAS[int(self.persona_id[i])]

            if peak_denied[i]:
                zone_label, snow_kind = "High Peak (wind-shut)", "none"
            elif sz[i] == 1:
                zone_label, snow_kind = "High Peak", P.snow_kind
            elif sz[i] == 0:
                zone_label, snow_kind = "Lower Slopes", L.snow_kind
            else:
                zone_label, snow_kind = "resort (closed)", "none"

            events.append(
                ReviewRequested(
                    agent_id=i,
                    persona_key=p.key,
                    persona_name=p.name,
                    satisfaction=float(self.satisfaction[i]),
                    reason=labels[driver],
                    weather=self._weather_str,
                    price_level=price_level,
                    game_day=day,
                    marketing_active=ops.marketing_active,
                    snow_kind=snow_kind,
                    zone=zone_label,
                )
            )
        return events

    # --- reproducibility ------------------------------------------------------
    def fingerprint(self) -> tuple:
        return (
            int(self.tick_count),
            self.persona_id.tobytes(),
            np.round(self.satisfaction, 6).tobytes(),
            self.present.tobytes(),
            self.bought_pass.tobytes(),
            self.ski_zone.tobytes(),
            round(self.cash, 4),
            round(self.day_revenue, 4),
        )
