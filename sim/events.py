"""Events exchanged across the sim <-> LLM boundary (the two queues in the TDD
diagram). The sim emits ReviewRequested; workers emit ReviewReady.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ReviewRequested:
    """Emitted by the tick when an agent's satisfaction crosses a threshold.
    Carries enough context for the LLM to write an in-character post."""
    agent_id: int
    persona_key: str
    persona_name: str
    satisfaction: float
    reason: str        # dominant driver, e.g. "lifts closed by the wind"
    weather: str
    price_level: str   # "discount" | "standard" | "premium"
    game_day: int
    marketing_active: bool = False     # was a marketing campaign running?
    snow_kind: str = "natural"         # "natural" | "artificial" | "none"
    zone: str = "resort"               # which zone the guest cared about / skied


@dataclass
class ReviewReady:
    """Emitted by a worker once the LLM (or cache) has produced a review.
    Applied to the feed on a tick boundary so sim state stays deterministic."""
    agent_id: int
    persona_name: str
    game_day: int
    review: dict       # {username, rating, sentiment, text}
    input_tokens: int
    output_tokens: int
    cached: bool
