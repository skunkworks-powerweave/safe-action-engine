"""ThompsonSamplingStrategy — Beta-Bernoulli posterior sampling.

For each arm, treats successes/failures as observations from a Bernoulli with a
conjugate Beta(prior_alpha, prior_beta) prior, samples theta_a from
Beta(alpha + s, beta + f), and picks the argmax.

``evaluate`` returns the deterministic posterior mean per arm,
``alpha / (alpha + beta)`` (callers wanting a Monte Carlo posterior win
probability re-call ``allocate`` many times).
"""
from __future__ import annotations

import random
from typing import Optional

from .base import (
    BanditStrategy,
    StrategyError,
)


class ThompsonSamplingStrategy(BanditStrategy):
    """Beta-Bernoulli Thompson sampling."""

    strategy_id = "thompson_sampling"

    def __init__(
        self,
        prior_alpha: float = 1.0,
        prior_beta: float = 1.0,
        rng: Optional[random.Random] = None,
    ) -> None:
        if prior_alpha <= 0 or prior_beta <= 0:
            raise StrategyError(
                f"prior_alpha and prior_beta must be positive; "
                f"got {prior_alpha}, {prior_beta}"
            )
        self.prior_alpha = prior_alpha
        self.prior_beta = prior_beta
        self._rng = rng or random.Random()

    def allocate(self, arms_state: dict[str, dict]) -> str:
        if not arms_state:
            raise StrategyError("No arms to allocate among")
        samples: dict[str, float] = {}
        for arm_id, state in arms_state.items():
            successes = int(state.get("successes", 0))
            failures = int(state.get("failures", 0))
            alpha = self.prior_alpha + successes
            beta = self.prior_beta + failures
            samples[arm_id] = self._rng.betavariate(alpha, beta)
        return max(samples, key=samples.__getitem__)

    def evaluate(self, arms_state: dict[str, dict]) -> dict[str, float]:
        scores: dict[str, float] = {}
        for arm_id, state in arms_state.items():
            successes = int(state.get("successes", 0))
            failures = int(state.get("failures", 0))
            alpha = self.prior_alpha + successes
            beta = self.prior_beta + failures
            scores[arm_id] = alpha / (alpha + beta)
        return scores
