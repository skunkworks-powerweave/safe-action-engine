"""RandomBaselineStrategy — uniform random allocator.

A control / reference floor against which the other strategies can be compared.
Not recommended for production traffic.
"""
from __future__ import annotations

import random
from typing import Optional

from .base import (
    BanditStrategy,
    StrategyError,
)


class RandomBaselineStrategy(BanditStrategy):
    """Uniform random arm selection."""

    strategy_id = "random_baseline"

    def __init__(self, rng: Optional[random.Random] = None) -> None:
        self._rng = rng or random.Random()

    def allocate(self, arms_state: dict[str, dict]) -> str:
        if not arms_state:
            raise StrategyError("No arms to allocate among")
        return self._rng.choice(list(arms_state.keys()))

    def evaluate(self, arms_state: dict[str, dict]) -> dict[str, float]:
        return {arm_id: 0.0 for arm_id in arms_state}
