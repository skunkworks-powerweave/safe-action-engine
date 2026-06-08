"""Strategy registry — resolves strategy_id -> BanditStrategy instance."""
from __future__ import annotations

from .base import BanditStrategy
from .epsilon_greedy import EpsilonGreedyStrategy
from .random_baseline import RandomBaselineStrategy
from .thompson_sampling import ThompsonSamplingStrategy
from .ucb1 import UCB1Strategy


class UnknownStrategy(KeyError):
    """Raised when ``resolve_strategy`` is given a strategy_id with no registered adapter."""


_STRATEGIES: dict[str, type[BanditStrategy]] = {
    "thompson_sampling": ThompsonSamplingStrategy,
    "epsilon_greedy": EpsilonGreedyStrategy,
    "ucb1": UCB1Strategy,
    "random_baseline": RandomBaselineStrategy,
}


def resolve_strategy(strategy_id: str, **kwargs) -> BanditStrategy:
    """Construct the registered BanditStrategy for ``strategy_id``.

    Forwards any kwargs to the strategy constructor (e.g. ``epsilon`` for
    EpsilonGreedy, ``rng`` for deterministic tests).

    Raises:
        UnknownStrategy: if ``strategy_id`` is not in the registry.
    """
    if strategy_id not in _STRATEGIES:
        raise UnknownStrategy(f"Unknown strategy_id: {strategy_id!r}")
    return _STRATEGIES[strategy_id](**kwargs)


def available_strategies() -> tuple[str, ...]:
    """Return the registered strategy ids, sorted for stable iteration."""
    return tuple(sorted(_STRATEGIES))
