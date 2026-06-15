"""Token + cost accounting (TDD success criterion c).

Rates are Claude Haiku 4.5: $1.00 / 1M input tokens, $5.00 / 1M output tokens.
A cache hit costs nothing (no API call), which is why the cache is a first-class
cost lever, not an afterthought.
"""
from __future__ import annotations

HAIKU_INPUT_PER_MTOK = 1.0
HAIKU_OUTPUT_PER_MTOK = 5.0


class CostTracker:
    def __init__(self, in_rate: float = HAIKU_INPUT_PER_MTOK, out_rate: float = HAIKU_OUTPUT_PER_MTOK):
        self.in_rate = in_rate
        self.out_rate = out_rate
        self.total_cost = 0.0
        self.total_calls = 0
        self.cache_hits = 0
        self.day_cost = 0.0
        self.day_calls = 0

    def record(self, input_tokens: int, output_tokens: int, cached: bool) -> None:
        if cached:
            self.cache_hits += 1
            return
        cost = input_tokens / 1e6 * self.in_rate + output_tokens / 1e6 * self.out_rate
        self.total_cost += cost
        self.day_cost += cost
        self.total_calls += 1
        self.day_calls += 1

    def roll_day(self) -> tuple[float, int]:
        out = (self.day_cost, self.day_calls)
        self.day_cost = 0.0
        self.day_calls = 0
        return out
