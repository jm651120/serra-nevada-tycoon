"""The game engine: the fixed-tick loop, the queues, and the worker pool.

This is the heart of the Phase 1 proof. The loop:
  1. drains finished reviews onto the feed (applied on a tick boundary),
  2. advances the authoritative sim (pure, fast, never awaits),
  3. enqueues new review requests with backpressure (drop, never stall),
  4. logs cost per game-day,
  5. sleeps to maintain the real-time cadence.

The single invariant: only step 2 mutates game state.
"""
from __future__ import annotations

import asyncio
import statistics
import time
from collections import deque
from dataclasses import asdict
from datetime import datetime, timezone

import numpy as np

from config import EngineConfig
from llm.cache import ReviewCache
from llm.client import LLMClient
from llm.cost import CostTracker
from llm.worker import review_worker
from sim.events import ReviewReady, ReviewRequested
from sim.state import GameState
from sim.weather import WeatherModel, WeatherProvider


class Broadcaster:
    """Fan-out of completed reviews to WebSocket subscribers."""

    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, item: ReviewReady) -> None:
        for q in self._subs:
            try:
                q.put_nowait(item)
            except asyncio.QueueFull:
                pass  # a slow UI must not slow the sim


class GameEngine:
    def __init__(self, config: EngineConfig, client: LLMClient, weather: WeatherProvider | None = None):
        self.cfg = config
        self.client = client

        # Weather is injected at the composition root (runners). Defaulting to
        # the synthetic model keeps the engine free of any pipeline/DB import —
        # it just consumes the WeatherProvider interface.
        self.weather = weather if weather is not None else WeatherModel(config.seed)
        self.rng = np.random.default_rng(config.seed)
        self.state = GameState(config, self.weather, self.rng)

        self.cost = CostTracker()
        self.cache = ReviewCache()
        self.feed: deque[ReviewReady] = deque(maxlen=200)
        self.broadcaster = Broadcaster()

        # Diagnostics
        self.tick_intervals: deque[float] = deque(maxlen=5000)
        self.reviews_requested = 0
        self.reviews_completed = 0
        self.dropped_queue_full = 0
        self.dropped_over_budget = 0
        self.day_reviews_enqueued = 0
        self.day_reviews_completed = 0  # reviews shown in the feed this game-day (incl. cached)
        self.total_marketing_spend = 0.0
        self.cannon_days = 0
        self.day_history: list[dict] = []  # one compact P&L row per closed game-day

        self._running = False
        self._last_day = 0
        self._worker_tasks: list[asyncio.Task] = []
        self._loop_task: asyncio.Task | None = None

    # --- lifecycle ------------------------------------------------------------
    async def start(self) -> None:
        self.request_q: asyncio.Queue[ReviewRequested] = asyncio.Queue(maxsize=self.cfg.request_queue_size)
        self.results_q: asyncio.Queue[ReviewReady] = asyncio.Queue()
        self._running = True
        for i in range(self.cfg.n_workers):
            self._worker_tasks.append(
                asyncio.create_task(
                    review_worker(f"w{i}", self.request_q, self.results_q, self.client, self.cache, self.cost)
                )
            )
        self._loop_task = asyncio.create_task(self._run_loop())

    async def wait(self) -> None:
        if self._loop_task is not None:
            await self._loop_task

    async def stop(self) -> None:
        self._running = False
        for t in self._worker_tasks:
            t.cancel()
        if self._loop_task is not None:
            self._loop_task.cancel()
        await asyncio.gather(*self._worker_tasks, self._loop_task, return_exceptions=True)

    def reset(self, config: EngineConfig) -> None:
        """Restart the game in place with a new config, keeping the running tick
        loop, worker tasks, queues, and WebSocket broadcaster alive (so live UI
        connections survive a restart). Safe to call between ticks."""
        self.cfg = config
        self.rng = np.random.default_rng(config.seed)
        self.state = GameState(config, self.weather, self.rng)
        self.cost = CostTracker()
        self.cache = ReviewCache()
        self.feed.clear()
        self.day_history.clear()
        self.reviews_requested = 0
        self.reviews_completed = 0
        self.dropped_queue_full = 0
        self.dropped_over_budget = 0
        self.day_reviews_enqueued = 0
        self.day_reviews_completed = 0
        self.total_marketing_spend = 0.0
        self.cannon_days = 0
        self._last_day = 0
        # Drop any stale review requests queued by the previous game.
        try:
            while True:
                self.request_q.get_nowait()
                self.request_q.task_done()
        except asyncio.QueueEmpty:
            pass

    # --- save / load ----------------------------------------------------------
    def to_save_dict(self) -> dict:
        return {
            "version": 1,
            "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "config": asdict(self.cfg),
            "state": self.state.snapshot_state(),
            "engine": {
                "day_history": list(self.day_history),
                "total_marketing_spend": self.total_marketing_spend,
                "cannon_days": self.cannon_days,
                "reviews_requested": self.reviews_requested,
                "reviews_completed": self.reviews_completed,
                "cost": {
                    "total_cost": self.cost.total_cost,
                    "total_calls": self.cost.total_calls,
                    "cache_hits": self.cost.cache_hits,
                },
            },
            "weather_start_day": getattr(self.weather, "start_day", 0),
        }

    def load_save_dict(self, payload: dict, weather: WeatherProvider) -> None:
        """Restore a saved game in place (keeps the tick loop, workers, and WS alive)."""
        cfg = EngineConfig(**payload["config"])
        self.cfg = cfg
        self.weather = weather
        self.rng = np.random.default_rng(cfg.seed)
        self.state = GameState(cfg, weather, self.rng)
        self.state.restore_state(payload["state"])

        e = payload.get("engine", {})
        self.day_history = list(e.get("day_history", []))
        self.total_marketing_spend = e.get("total_marketing_spend", 0.0)
        self.cannon_days = e.get("cannon_days", 0)
        self.reviews_requested = e.get("reviews_requested", 0)
        self.reviews_completed = e.get("reviews_completed", 0)
        c = e.get("cost", {})
        self.cost.total_cost = c.get("total_cost", 0.0)
        self.cost.total_calls = c.get("total_calls", 0)
        self.cost.cache_hits = c.get("cache_hits", 0)

        self._last_day = self.state.game_day
        self.day_reviews_enqueued = 0
        self.day_reviews_completed = 0
        self.feed.clear()
        try:
            while True:
                self.request_q.get_nowait()
                self.request_q.task_done()
        except asyncio.QueueEmpty:
            pass

    async def drain_inflight(self, grace_seconds: float) -> None:
        """Let workers finish in-flight reviews after the loop stops, then
        collect them — purely so the headless report shows completed reviews."""
        await asyncio.sleep(grace_seconds)
        self._drain_results()

    # --- the loop -------------------------------------------------------------
    async def _run_loop(self) -> None:
        target = self.cfg.tick_interval
        next_t = time.perf_counter()
        last = next_t
        while self._running:
            now = time.perf_counter()
            self.tick_intervals.append(now - last)
            last = now

            self._drain_results()
            events = self.state.step()
            self._enqueue(events)
            self._maybe_roll_day()

            if self.cfg.total_ticks is not None and self.state.tick_count >= self.cfg.total_ticks:
                self._running = False
                break

            next_t += target
            sleep = next_t - time.perf_counter()
            if sleep > 0:
                await asyncio.sleep(sleep)
            else:
                # Fell behind schedule: reset baseline and yield so workers run.
                next_t = time.perf_counter()
                await asyncio.sleep(0)

    def _drain_results(self) -> None:
        while True:
            try:
                rr = self.results_q.get_nowait()
            except asyncio.QueueEmpty:
                break
            self.results_q.task_done()
            self.reviews_completed += 1
            self.day_reviews_completed += 1
            self.feed.append(rr)
            self.broadcaster.publish(rr)

    def _enqueue(self, events: list[ReviewRequested]) -> None:
        for ev in events:
            self.reviews_requested += 1
            if self.day_reviews_enqueued >= self.cfg.max_reviews_per_day:
                self.dropped_over_budget += 1  # hard daily LLM budget
                continue
            try:
                self.request_q.put_nowait(ev)
                self.day_reviews_enqueued += 1
            except asyncio.QueueFull:
                self.dropped_queue_full += 1  # backpressure: drop, never stall

    def _maybe_roll_day(self) -> None:
        if self.state.game_day != self._last_day:
            cost, calls = self.cost.roll_day()
            day_reviews = self.day_reviews_completed
            self.day_reviews_completed = 0
            p = self.state.last_day_pnl
            if p is not None:
                self.total_marketing_spend += p["marketing"]
                if p["cannon_ran"]:
                    self.cannon_days += 1
                self.day_history.append({
                    "day": p["day"], "cash": p["cash"], "profit": p["profit"],
                    "revenue": p["revenue"], "costs": p["costs"],
                    "visitors": p["visitors"], "passes": p["passes"],
                })
                zstat = " ".join(
                    f"{k[0].upper()}:{'on' if v['runs_open'] else 'off'}" for k, v in p["zones"].items()
                )
                tags = []
                if p["marketing"]:
                    tags.append(f"mkt€{p['marketing']:.0f}")
                if p["cannon_ran"]:
                    tags.append("cannons")
                tag = ("  " + " ".join(tags)) if tags else ""
                print(
                    f"[day {p['day']:>2}] vis={p['visitors']:>3} pass={p['passes']:>3} "
                    f"rev=€{p['revenue']:>7.0f} cost=€{p['costs']:>6.0f} "
                    f"profit=€{p['profit']:>+8.0f} cash=€{p['cash']:>9.0f} "
                    f"zones[{p['open_zones']}/2] {zstat}{tag} | feed {day_reviews:>2} ({calls} api ${cost:.4f})"
                )
            self._last_day = self.state.game_day
            self.day_reviews_enqueued = 0

    # --- reporting ------------------------------------------------------------
    def tick_stats_ms(self) -> dict:
        vals = [v * 1000 for v in list(self.tick_intervals)[3:]]  # skip warmup
        if not vals:
            return {"mean": 0.0, "median": 0.0, "p95": 0.0}
        vals_sorted = sorted(vals)
        p95 = vals_sorted[min(len(vals_sorted) - 1, int(len(vals_sorted) * 0.95))]
        return {
            "mean": round(statistics.fmean(vals), 1),
            "median": round(statistics.median(vals), 1),
            "p95": round(p95, 1),
        }

    def snapshot(self) -> dict:
        s = self.state
        w_now = s._ops.weather if s._ops is not None else s.weather.for_day(s.game_day)
        return {
            "game_day": int(s.game_day),
            "tick": int(s.tick_count),
            "weather": w_now.summary,
            "weather_detail": {
                "temp_c": round(w_now.temp_c, 1),
                "snow_quality": round(w_now.snow_quality, 2),
                "wind_kmh": round(w_now.wind_kmh, 0),
                "storm": round(w_now.storm_probability, 2),
            },
            "agents": int(self.cfg.n_agents),
            "avg_satisfaction": round(float(s.satisfaction.mean()), 1),
            "reviews": {
                "requested": self.reviews_requested,
                "completed": self.reviews_completed,
                "dropped_queue_full": self.dropped_queue_full,
                "dropped_over_budget": self.dropped_over_budget,
            },
            "cost_total_usd": round(self.cost.total_cost, 4),
            "cache_hits": self.cost.cache_hits,
            "tick_ms": self.tick_stats_ms(),
            "economy": {
                "cash": round(s.cash, 0),
                "lift_price": s.lift_price,
                "marketing_per_day": self.cfg.marketing_per_day,
                "cannons_owned": self.cfg.cannons_owned,
                "cannon_days": self.cannon_days,
                "present_now": int(s.present.sum()),
                "visited_today": int(s.visited_today.sum()),
                "passes_today": int(s.day_passes),
                "revenue_today": round(s.day_revenue, 0),
                "zones": [
                    {"key": z.key, "name": z.name, "runs_open": z.runs_open,
                     "snow_kind": z.snow_kind, "effective_snow": z.effective_snow,
                     "temp_c": z.temp_c, "wind_kmh": z.wind_kmh, "cannon_ran": z.cannon_ran,
                     "unlocked": z.unlocked}
                    for z in (s._ops.zones.values() if s._ops is not None else [])
                ],
                "any_open": (s._ops.any_open if s._ops is not None else None),
                "peak_unlocked": s.peak_unlocked,
                "peak_build_cost": self.cfg.peak_build_cost,
                "last_day": s.last_day_pnl,
            },
            "history": list(self.day_history)[-180:],
            "recent_feed": [
                {**r.review, "game_day": r.game_day, "cached": r.cached}
                for r in list(self.feed)[-10:]
            ],
        }
