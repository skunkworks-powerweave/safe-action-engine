"""UCB1Strategy — upper confidence bound bandit allocator.

For each arm, computes ``mean + sqrt(2 * ln(N_total) / n_arm)`` (Auer et al.,
2002) and picks the argmax. Unsampled arms get an infinite bound (forced
exploration). Cold start (no arm sampled yet) deterministically picks the
lexicographically-first arm to keep tie-break behavior reproducible across runs.
"""
from __future__ import annotations

import math

from .base import (
    BanditStrategy,
    StrategyError,
)


class UCB1Strategy(BanditStrategy):
    """UCB1 (Auer et al. 2002) deterministic allocator."""

    strategy_id = "ucb1"

    def allocate(self, arms_state: dict[str, dict]) -> str:
        if not arms_state:
            raise StrategyError("No arms to allocate among")
        total_n = sum(
            int(s.get("successes", 0)) + int(s.get("failures", 0))
            for s in arms_state.values()
        )
        if total_n == 0:
            # Cold start — pick first arm deterministically by sort order.
            return sorted(arms_state.keys())[0]
        bounds: dict[str, float] = {}
        for arm_id, state in arms_state.items():
            successes = int(state.get("successes", 0))
            failures = int(state.get("failures", 0))
            n = successes + failures
            if n == 0:
                # Unsampled arm — give it priority via infinite bound.
                bounds[arm_id] = float("inf")
            else:
                mean = successes / n
                bound = mean + math.sqrt(2.0 * math.log(total_n) / n)
                bounds[arm_id] = bound
        return max(bounds, key=bounds.__getitem__)

    def evaluate(self, arms_state: dict[str, dict]) -> dict[str, float]:
        scores: dict[str, float] = {}
        for arm_id, state in arms_state.items():
            successes = int(state.get("successes", 0))
            failures = int(state.get("failures", 0))
            n = successes + failures
            scores[arm_id] = (successes / n) if n > 0 else 0.0
        return scores
