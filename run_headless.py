"""Headless runner — the Phase 1 proof.

Runs the deterministic sim + async LLM loop with NO UI, then prints a report
that checks the three success criteria:

  (a) tick cadence stays near target even with high LLM latency,
  (b) determinism is covered by the test suite (see tests/),
  (c) cost per game-day is measured and logged.

Examples (PowerShell):
  python run_headless.py
  python run_headless.py --latency 8 --queue 4 --ticks 256   # force drops
  python run_headless.py --real                              # real Claude (needs ANTHROPIC_API_KEY)
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time

# Reviews and weather contain non-ASCII (é, °, —); make the console render them.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001 - older/locked stdout: leave as-is
    pass

from config import DAY_TICKS, EngineConfig
from llm.client import make_client
from pipeline.config import DEFAULT_DB
from pipeline.provider import make_weather_provider
from sim.engine import GameEngine


async def main(args: argparse.Namespace) -> None:
    cfg = EngineConfig(
        seed=args.seed,
        n_agents=args.agents,
        tick_interval=args.tick_interval,
        request_queue_size=args.queue,
        n_workers=args.workers,
        max_reviews_per_day=args.budget,
        total_ticks=args.ticks,
        lift_price=args.price,
        marketing_per_day=args.marketing,
        cannons_owned=args.cannons,
        peak_unlocked=args.peak,
    )
    client = make_client(use_real=args.real, latency_s=args.latency, seed=args.seed)
    sd = None if args.start_day < 0 else args.start_day  # <0 -> auto grace-period start
    weather = make_weather_provider(args.weather, args.weather_db, args.seed, sd)
    weather_label = getattr(weather, "label", "synthetic (seeded)")

    print("=" * 64)
    print("Serra Nevada Tycoon — Phase 1 headless proof")
    print(f"  mode            : {'REAL Claude' if args.real else f'mock (latency {args.latency}s)'}")
    print(f"  weather         : {weather_label}")
    print(f"  season start    : day {getattr(weather, 'start_day', 0)}{' (grace)' if args.start_day < 0 else ''}")
    print(f"  agents          : {cfg.n_agents}")
    print(f"  high peak       : {'built' if cfg.peak_unlocked else f'LOCKED (€{cfg.peak_build_cost:,.0f} to build)'}")
    print(f"  lift price      : €{cfg.lift_price:.0f}")
    print(f"  marketing       : €{cfg.marketing_per_day:.0f}/day{'' if cfg.marketing_per_day else ' (off)'}")
    print(f"  snow cannons    : {'owned' if cfg.cannons_owned else 'not built'}")
    print(f"  target tick     : {cfg.tick_interval * 1000:.0f} ms")
    print(f"  queue size      : {cfg.request_queue_size}   workers: {cfg.n_workers}")
    print(f"  budget/day      : {cfg.max_reviews_per_day} reviews")
    print(f"  ticks to run    : {cfg.total_ticks}  (~{cfg.total_ticks / DAY_TICKS:.1f} game-days)")
    print("=" * 64)

    engine = GameEngine(cfg, client, weather=weather)
    wall0 = time.perf_counter()
    await engine.start()
    await engine.wait()

    grace = (args.latency * 1.5 + 1.0) if not args.real else 15.0
    print(f"\n…loop finished; waiting {grace:.0f}s for in-flight reviews…")
    await engine.drain_inflight(grace)
    await engine.stop()
    wall = time.perf_counter() - wall0

    engine.state.force_close_day()  # finalize the in-progress day for the report
    snap = engine.snapshot()
    tick = snap["tick_ms"]
    days = max(1, engine.state.tick_count / DAY_TICKS)
    target_ms = cfg.tick_interval * 1000

    print("\n" + "-" * 64)
    print("REPORT")
    print("-" * 64)
    print(f"wall clock              : {wall:.1f}s for {engine.state.tick_count} ticks")
    print(f"tick interval (ms)      : target={target_ms:.0f}  median={tick['median']}  p95={tick['p95']}")
    print(f"reviews requested       : {snap['reviews']['requested']}")
    print(f"reviews completed       : {snap['reviews']['completed']}")
    print(f"dropped (queue full)    : {snap['reviews']['dropped_queue_full']}")
    print(f"dropped (over budget)   : {snap['reviews']['dropped_over_budget']}")
    print(f"cache hits              : {snap['cache_hits']}")
    print(f"total cost              : ${snap['cost_total_usd']:.4f}")
    print(f"cost / game-day         : ${snap['cost_total_usd'] / days:.4f}")

    econ = snap["economy"]
    pnl = econ["last_day"]
    net = econ["cash"] - cfg.starting_cash
    print("-" * 64)
    print("ECONOMY")
    print(f"lift price              : €{cfg.lift_price:.0f}/day pass")
    print(f"marketing               : €{cfg.marketing_per_day:,.0f}/day  (total €{engine.total_marketing_spend:,.0f})")
    if cfg.cannons_owned:
        print(f"snow cannons            : owned (capex €{cfg.cannon_capex:,.0f}); ran {engine.cannon_days} days")
    else:
        print("snow cannons            : not built")
    print(f"starting cash           : €{cfg.starting_cash:,.0f}")
    print(f"final cash              : €{econ['cash']:,.0f}")
    print(f"net cash change         : €{net:+,.0f}  ({net / days:+,.0f}/game-day)")
    if cfg.cannons_owned:
        print(f"   (includes one-time cannon capex €{cfg.cannon_capex:,.0f})")
    if pnl is not None:
        zstr = " ".join(
            f"{k}:{'open' if v['runs_open'] else 'shut'}/{v['snow_kind']}" for k, v in pnl["zones"].items()
        )
        print(
            f"last closed day         : day {pnl['day']}  visitors={pnl['visitors']} "
            f"passes={pnl['passes']}  profit=€{pnl['profit']:+,.0f}  zones[{pnl['open_zones']}/2] {zstr}"
        )

    # Criterion (a): latency absorbed -> median tick stays near target.
    crit_a = tick["median"] <= target_ms * 2.0
    # Criterion (c): cost/day below a target (example threshold $0.05).
    crit_c = (snap["cost_total_usd"] / days) < 0.05
    print("-" * 64)
    print(f"[{'PASS' if crit_a else 'FAIL'}] (a) tick cadence absorbs LLM latency")
    print(f"[{'PASS' if crit_c else 'FAIL'}] (c) cost/game-day < $0.05")
    print("       (b) determinism is asserted by:  pytest tests/test_determinism.py")
    print("-" * 64)

    if engine.feed:
        print("\nsample reviews:")
        for rr in list(engine.feed)[-5:]:
            r = rr.review
            print(f"  @{r['username']:<22} {r['rating']}/5  {r['text']}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Serra Nevada Tycoon — Phase 1 headless proof")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--agents", type=int, default=500)
    p.add_argument("--start-day", dest="start_day", type=int, default=-1,
                   help="season offset; <0 = auto grace-period start (easiest window)")
    p.add_argument("--peak", action="store_true", help="start with the High Peak lift already built")
    p.add_argument("--price", type=float, default=40.0, help="lift day-pass price € (the player's lever)")
    p.add_argument("--marketing", type=float, default=0.0, help="daily marketing spend € (boosts arrivals + expectations)")
    p.add_argument("--cannons", action="store_true", help="buy snow cannons (capex) to make snow on cold dry days")
    p.add_argument("--ticks", type=int, default=192, help="total ticks (192 = 6 game-days)")
    p.add_argument("--tick-interval", dest="tick_interval", type=float, default=0.1,
                   help="real seconds per tick (the cadence target)")
    p.add_argument("--latency", type=float, default=5.0, help="injected mock LLM latency (s)")
    p.add_argument("--queue", type=int, default=16, help="request queue size (backpressure)")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--budget", type=int, default=16, help="max LLM reviews per game-day")
    p.add_argument("--real", action="store_true", help="use real Claude (needs ANTHROPIC_API_KEY)")
    p.add_argument("--weather", choices=["auto", "synthetic", "gold"], default="auto",
                   help="weather source: gold table, synthetic generator, or auto")
    p.add_argument("--weather-db", dest="weather_db", default=str(DEFAULT_DB),
                   help="path to the SQLite weather DB (gold table)")
    return p.parse_args()


if __name__ == "__main__":
    asyncio.run(main(parse_args()))
