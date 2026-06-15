"""Async LLM worker.

Consumes ReviewRequested from the request queue, produces ReviewReady on the
results queue. Concurrency is bounded by the number of workers (TDD §3). A
failed review must never crash the worker or stall the sim — it is logged and
dropped.
"""
from __future__ import annotations

import asyncio

from llm.cache import ReviewCache
from llm.client import LLMClient
from llm.cost import CostTracker
from sim.events import ReviewReady, ReviewRequested


async def review_worker(
    name: str,
    request_q: "asyncio.Queue[ReviewRequested]",
    results_q: "asyncio.Queue[ReviewReady]",
    client: LLMClient,
    cache: ReviewCache,
    cost: CostTracker,
) -> None:
    while True:
        req = await request_q.get()
        try:
            cached_review = cache.get(req)
            if cached_review is not None:
                review, in_tok, out_tok, is_cached = cached_review, 0, 0, True
            else:
                review, in_tok, out_tok = await client.generate_review(req)
                cache.put(req, review)
                is_cached = False

            cost.record(in_tok, out_tok, is_cached)
            await results_q.put(
                ReviewReady(
                    agent_id=req.agent_id,
                    persona_name=req.persona_name,
                    game_day=req.game_day,
                    review=review,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    cached=is_cached,
                )
            )
        except Exception as exc:  # noqa: BLE001 - resilience over correctness here
            print(f"[{name}] review failed (dropped): {exc!r}")
        finally:
            request_q.task_done()
