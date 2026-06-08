"""bandit_strategies — pluggable multi-armed bandit allocation strategies.

Four allocators over a generic ``{arm_id: {"successes": int, "failures": int}}``
mapping, behind one interface, resolvable by id:

    from bandit_strategies import resolve_strategy

    strat = resolve_strategy("thompson_sampling")
    chosen = strat.allocate({"a": {"successes": 9, "failures": 1},
                             "b": {"successes": 2, "failures": 8}})

Strategies:

- ``ThompsonSamplingStrategy`` — Beta-Bernoulli conjugate posterior sampling
- ``EpsilonGreedyStrategy``     — explore with prob epsilon, else exploit the best mean
- ``UCB1Strategy``              — Auer 2002 upper confidence bound (deterministic)
- ``RandomBaselineStrategy``    — uniform random control

Every strategy takes an injectable ``random.Random`` so allocation is fully
reproducible in tests. See ``docs/API.md`` and ``examples/minimal``.
"""
from __future__ import annotations

from .base import (
    BanditStrategy,
    InsufficientSamples,
    StrategyError,
)
from .epsilon_greedy import EpsilonGreedyStrategy
from .random_baseline import RandomBaselineStrategy
from .registry import (
    UnknownStrategy,
    available_strategies,
    resolve_strategy,
)
from .thompson_sampling import ThompsonSamplingStrategy
from .ucb1 import UCB1Strategy

__all__ = [
    "BanditStrategy",
    "StrategyError",
    "InsufficientSamples",
    "ThompsonSamplingStrategy",
    "EpsilonGreedyStrategy",
    "UCB1Strategy",
    "RandomBaselineStrategy",
    "resolve_strategy",
    "available_strategies",
    "UnknownStrategy",
]

__version__ = "1.0.0"
