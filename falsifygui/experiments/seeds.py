"""Deterministic task-order resolution.

FormRules itself has no randomized content, so the BrowserGym `seed`
argument only needs to make each episode's `episode_id` unique and
reproducible (see FormRulesTask.episode_id). This module's job is resolving
*task order* deterministically, since order effects are a first-class
experimental variable (README "Order effects" / "Scientific validity
concerns"): normal-before-exception (the default curriculum),
exception-before-normal, and seeded-random order should all be comparable
across runs given the same seed.
"""

from __future__ import annotations

import random


def resolve_task_order(order: list[str], order_mode: str, seed: int) -> list[str]:
    if order_mode == "fixed":
        return list(order)
    if order_mode == "seeded_random":
        rng = random.Random(seed)
        shuffled = list(order)
        rng.shuffle(shuffled)
        return shuffled
    raise ValueError(f"unknown order_mode {order_mode!r}, expected 'fixed' or 'seeded_random'")
