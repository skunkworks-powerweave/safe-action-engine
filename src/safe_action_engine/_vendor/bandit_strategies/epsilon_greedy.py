"""EpsilonGreedyStrategy — pick the best observed mean with probability (1-epsilon),
otherwise pick uniformly at random.
"""
from __future__ import annotations

import random
from typing import Optional

from .base import (
    BanditStrategy,
    StrategyError,
)


class EpsilonGreedyStrategy(BanditStrategy):
    """Epsilon-greedy multi-armed bandit allocator."""

    strategy_id = "epsilon_greedy"

    def __init__(
        self,
        epsilon: float = 0.10,
        rng: Optional[random.Random] = None,
    ) -> None:
        if not (0.0 <= epsilon <= 1.0):
            raise StrategyError(f"epsilon must be in [0,1], got {epsilon}")
        self.epsilon = epsilon
        self._rng = rng or random.Random()

    def allocate(self, arms_state: dict[str, dict]) -> str:
        if not arms_state:
            raise StrategyError("No arms to allocate among")
        if self._rng.random() < self.epsilon:
            # Explore: uniform random across arms.
            return self._rng.choice(list(arms_state.keys()))
        # Exploit: greedy on observed mean reward.
        scores = self.evaluate(arms_state)
        return max(scores, key=scores.__getitem__)

    def evaluate(self, arms_state: dict[str, dict]) -> dict[str, float]:
        scores: dict[str, float] = {}
        for arm_id, state in arms_state.items():
            successes = int(state.get("successes", 0))
            failures = int(state.get("failures", 0))
            n = successes + failures
            scores[arm_id] = (successes / n) if n > 0 else 0.0
        return scores
