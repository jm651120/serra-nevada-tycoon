"""Customer personas as parameter vectors (Tier-0 agent model, TDD §3).

A persona is NOT an LLM. It is a small vector of weights that drives the
vectorized utility-AI in state.py. The LLM only ever sees the persona *name*
when it writes a review — it never makes a movement or purchase decision.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Persona:
    key: str
    name: str
    price_sensitivity: float  # 0..1  how much high prices hurt (and deter purchase)
    cold_tolerance: float     # 0..1  1 = unbothered by cold
    skill: float              # 0..1  1 = relishes challenging snow
    patience: float           # 0..1  1 = tolerates lift closures/queues
    post_propensity: float    # 0..1  likelihood of posting when opinionated
    spend_affinity: float     # 0..1  ancillary (bar/food) spend appetite


PERSONAS: list[Persona] = [
    #                                          price cold skill patc post spend
    Persona("wealthy_expert",   "Wealthy Expert",   0.10, 0.80, 0.90, 0.50, 0.70, 0.80),
    Persona("budget_beginner",  "Budget Beginner",  0.90, 0.40, 0.20, 0.40, 0.60, 0.20),
    Persona("family",           "Family",           0.60, 0.50, 0.40, 0.30, 0.80, 0.60),
    Persona("apres_ski_social", "Après-Ski Social", 0.40, 0.60, 0.30, 0.60, 0.90, 0.90),
]


def persona_arrays() -> dict[str, np.ndarray]:
    """Columnar (struct-of-arrays) view for vectorized math."""
    return {
        "price_sensitivity": np.array([p.price_sensitivity for p in PERSONAS]),
        "cold_tolerance":    np.array([p.cold_tolerance for p in PERSONAS]),
        "skill":             np.array([p.skill for p in PERSONAS]),
        "patience":          np.array([p.patience for p in PERSONAS]),
        "post_propensity":   np.array([p.post_propensity for p in PERSONAS]),
        "spend_affinity":    np.array([p.spend_affinity for p in PERSONAS]),
    }
