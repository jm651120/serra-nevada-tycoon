"""Criterion (a): the tick loop absorbs LLM latency and drops under load
instead of stalling.

Runs the real async engine with a deliberately slow mock client and a tiny
queue, then asserts: cadence held, all ticks completed, requests were dropped
(not blocked).
"""
from __future__ import annotations

import asyncio
import statistics

from config import EngineConfig
from llm.client import MockLLMClient
from sim.engine import GameEngine


def test_latency_absorbed_and_drops_not_stall():
    async def scenario():
        cfg = EngineConfig(
            seed=1,
            n_agents=60,
            tick_interval=0.05,        # 50 ms target
            total_ticks=100,           # ~5 s of wall clock
            request_queue_size=4,      # tiny -> fills fast
            n_workers=2,
            max_reviews_per_day=10_000,  # don't let the budget mask queue drops
        )
        client = MockLLMClient(latency_s=2.0, jitter_s=0.0, seed=1)  # 40x the tick
        engine = GameEngine(cfg, client)
        await engine.start()
        await engine.wait()
        intervals = list(engine.tick_intervals)[5:]  # skip warmup
        completed_ticks = engine.state.tick_count
        dropped = engine.dropped_queue_full
        await engine.stop()
        return intervals, completed_ticks, dropped

    intervals, completed_ticks, dropped = asyncio.run(scenario())

    target = 0.05
    median = statistics.median(intervals)

    # (a) cadence held despite 2 s LLM latency (generous bound for OS jitter)
    assert median < target * 3, f"median tick {median:.4f}s drifted from target {target}s"
    # the loop actually completed every tick — it never stalled on the LLM
    assert completed_ticks >= 100, completed_ticks
    # backpressure dropped requests rather than blocking the producer
    assert dropped > 0, "expected queue-full drops under load"
