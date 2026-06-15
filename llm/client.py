"""LLM clients: a mock (default) and the real Claude client.

The mock lets Phase 1 run with zero cost and no API key, while still exercising
the full async path — including injected latency, which is the whole point of
the proof. The real client is wired and ready; flip to it with --real (or
USE_REAL_LLM=1 for the server).
"""
from __future__ import annotations

import asyncio
import json
import random
from typing import Protocol

from config import HIGH_THRESHOLD
from sim.events import ReviewRequested

# Structured-output schema for a review. Note: numeric min/max are NOT supported
# by structured outputs, so rating uses an enum.
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "username":  {"type": "string"},
        "rating":    {"type": "integer", "enum": [1, 2, 3, 4, 5]},
        "sentiment": {"type": "string", "enum": ["positive", "mixed", "negative"]},
        "text":      {"type": "string"},
    },
    "required": ["username", "rating", "sentiment", "text"],
    "additionalProperties": False,
}

# The large, stable prefix — persona bible + house rules. Cache this (see the
# real client). Keep all volatile per-request context OUT of here.
SYSTEM_PROMPT = """You write short, realistic social-media posts from customers \
of a snowboarding & ski resort in Serra Nevada, Spain.

Rules:
- Stay in character for the given persona.
- One or two sentences. Casual, like a real post. No hashtag spam.
- The rating (1-5) and sentiment must match how the customer feels.
- Mention the concrete reason driving their mood.
- If a marketing campaign was running but conditions were poor (closed runs or
  terrible snow), the guest feels mis-sold — lean into "false advertising" anger.
- If the snow is artificial (man-made) and conditions were decent, the guest may
  be pleasantly surprised — praise the snowmaking ("great for fake snow").
- If the snow is artificial but they are still unhappy, they may grumble about
  "icy machine snow".
- The resort has two zones: the High Peak (advanced terrain, exposed, often
  wind-closed) and the Lower Slopes (beginner-friendly, sheltered). Expert guests
  are furious when the High Peak is wind-shut; beginners/families are perfectly
  happy on the Lower Slopes and don't care about the Peak.
Return only the structured review."""


class LLMClient(Protocol):
    async def generate_review(self, req: ReviewRequested) -> tuple[dict, int, int]:
        """Return (review_dict, input_tokens, output_tokens)."""
        ...


class MockLLMClient:
    """Stand-in for Claude.

    IMPORTANT: the injected delay uses ``asyncio.sleep`` (non-blocking) on
    purpose. ``time.sleep`` here would freeze the entire game loop — which is
    exactly the failure mode this architecture exists to prevent.
    """

    def __init__(self, latency_s: float = 5.0, jitter_s: float = 1.0, seed: int = 0):
        self.latency_s = latency_s
        self.jitter_s = jitter_s
        self._rng = random.Random(seed)

    async def generate_review(self, req: ReviewRequested) -> tuple[dict, int, int]:
        await asyncio.sleep(self.latency_s + self._rng.uniform(0.0, self.jitter_s))
        happy = req.satisfaction > HIGH_THRESHOLD
        rating = 5 if happy else 1
        sentiment = "positive" if happy else "negative"

        # Reflect the expectation-vs-reality context (zone + marketing + snow kind).
        zone = req.zone
        if happy:
            if req.snow_kind == "artificial":
                text = f"Didn't expect much, but the man-made snow on the {zone} held up — {req.reason}. {req.weather}."
            else:
                text = f"Loved the {zone} — {req.reason}. {req.weather}."
        else:
            if "wind-shut" in zone:
                text = f"Came for the High Peak and it was wind-shut AGAIN — {req.reason}. {req.weather}."
            elif req.marketing_active and req.snow_kind == "none":
                text = f"False advertising! The ads promised a winter wonderland, I got {req.reason}. {req.weather}."
            elif req.marketing_active:
                text = f"All that hype and then... {req.reason}. {req.weather}. Felt totally mis-sold."
            else:
                text = f"Gutted — {req.reason}. {req.weather}."
        text += f" ({req.price_level} pricing)"

        review = {
            "username": f"{req.persona_key}_{req.agent_id}",
            "rating": rating,
            "sentiment": sentiment,
            "text": text,
        }
        # Plausible token counts so the cost path is exercised in mock mode too.
        return review, 520, 90


class ClaudeLLMClient:
    """Real Claude client. Reviews are short and not latency-sensitive, so for
    production you would route these through the Batch API (50% cheaper). This
    online path is the simplest correct version."""

    def __init__(self, model: str = "claude-haiku-4-5"):
        from anthropic import AsyncAnthropic  # imported lazily so mock mode needs no SDK

        self._client = AsyncAnthropic()  # reads ANTHROPIC_API_KEY
        self.model = model

    async def generate_review(self, req: ReviewRequested) -> tuple[dict, int, int]:
        user = (
            f"Persona: {req.persona_name}\n"
            f"Satisfaction: {req.satisfaction:.0f}/100\n"
            f"Main driver: {req.reason}\n"
            f"Zone: {req.zone}\n"
            f"Weather: {req.weather}\n"
            f"Snow: {req.snow_kind} (natural / artificial / none)\n"
            f"Marketing campaign running: {'yes' if req.marketing_active else 'no'}\n"
            f"Pricing: {req.price_level}\n"
            "Write their post."
        )
        resp = await self._client.messages.create(
            model=self.model,
            max_tokens=200,
            # cache_control marks the stable prefix as cacheable. It only takes
            # effect once SYSTEM_PROMPT exceeds the model's minimum cacheable
            # prefix (~2048 tokens for Haiku); the demo prompt is shorter, so
            # this is a no-op until you flesh out the persona bible.
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": REVIEW_SCHEMA}},
        )
        text = next(b.text for b in resp.content if b.type == "text")
        review = json.loads(text)
        u = resp.usage
        return review, int(u.input_tokens), int(u.output_tokens)


def make_client(use_real: bool, latency_s: float, seed: int) -> LLMClient:
    if use_real:
        return ClaudeLLMClient()
    return MockLLMClient(latency_s=latency_s, seed=seed)
