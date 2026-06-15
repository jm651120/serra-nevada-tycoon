"""Exact-match review cache (TDD §3).

Many (persona, situation) pairs repeat — a Budget Beginner furious about
overpriced passes on a cold day will recur. Serving a cached review for a
repeated situation avoids an API call entirely. This is the in-process mirror
of the Redis response-cache the TDD proposes for scale.
"""
from __future__ import annotations

from config import LOW_THRESHOLD
from sim.events import ReviewRequested


class ReviewCache:
    def __init__(self) -> None:
        self._d: dict[tuple, dict] = {}

    def _key(self, req: ReviewRequested) -> tuple:
        bucket = "low" if req.satisfaction < LOW_THRESHOLD else "high"
        return (req.persona_key, req.reason, req.price_level, bucket)

    def get(self, req: ReviewRequested) -> dict | None:
        return self._d.get(self._key(req))

    def put(self, req: ReviewRequested, review: dict) -> None:
        self._d[self._key(req)] = review
