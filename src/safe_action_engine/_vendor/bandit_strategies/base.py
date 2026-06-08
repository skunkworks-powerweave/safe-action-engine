"""Abstract base for pluggable multi-armed bandit allocation strategies.

A :class:`BanditStrategy` decides which arm to pull next and computes a per-arm
score from observed arm statistics. Concrete strategies (Thompson sampling,
epsilon-greedy, UCB1, random baseline) all share this interface so a caller can
swap one for another by id without touching the surrounding code.

Arm statistics are a plain mapping ``{arm_id: {"successes": int, "failures": int}}``
(Bernoulli reward bookkeeping). No domain vocabulary is baked in.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class StrategyError(Exception):
    """Generic strategy failure (empty arm set, bad configuration, etc.)."""


class InsufficientSamples(StrategyError):
    """Raised when a strategy cannot produce a meaningful score due to lack of data."""


class BanditStrategy(ABC):
    """Abstract base — concrete subclasses pick which arm to pull next +
    compute per-arm scores.

    Subclasses MUST set the ``strategy_id`` class attribute to a stable string
    (used by the registry to resolve them) and implement both ``allocate`` and
    ``evaluate``.
    """

    strategy_id: str = ""

    @abstractmethod
    def allocate(self, arms_state: dict[str, dict]) -> str:
        """Given per-arm state ``{arm_id: {"successes": int, "failures": int, ...}}``,
        return the arm_id chosen for the next pull."""
        raise NotImplementedError

    @abstractmethod
    def evaluate(self, arms_state: dict[str, dict]) -> dict[str, float]:
        """Compute a per-arm score (posterior mean, UCB upper bound, mean reward,
        etc.). Returns ``{arm_id: score}``."""
        raise NotImplementedError
