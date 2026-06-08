"""Provider registry + the default-safe test-mode gate.

This is the load-bearing module. Two invariants matter:

1. **Default-safe.** :func:`is_test_mode_active` returns ``True`` for every env
   value except the literal lowercase string ``"false"`` — including unset,
   ``"True"``, ``"FALSE"``, ``"yes"``, ``"1"``, and ``""``. Only an explicit,
   exact ``"false"`` opts into real dispatch. This mirrors the conservative
   discipline you want around any "actually send it" switch: ambiguity always
   resolves to *don't*.

2. **The gate runs first.** :func:`resolve_provider` checks the test-mode gate
   **before** it touches the registry of real providers. In test mode it returns
   a :class:`~byoi_provider_kit.providers.NullProvider` for the requested channel
   and never looks a real provider up — so a misconfigured or missing real
   provider cannot accidentally send while the kit is in test mode. Only when the
   gate is open does it consult the registry, and an unknown channel or provider
   id then raises a typed :class:`UnknownProvider`.

You drive the gate with a single env var (default name ``PROVIDER_TEST_MODE``).
You can also inject a custom predicate for testing or for a non-env source.

Pure stdlib; imports on bare Python 3.9.
"""
from __future__ import annotations

import os
from typing import Callable, Dict, List, Optional, Type

from .providers import (
    TEST_MODE_ENV_VAR,
    NullProvider,
    Provider,
)

#: A predicate deciding whether the kit is in (default-safe) test mode.
TestModePredicate = Callable[[], bool]


# ── Exceptions ─────────────────────────────────────────────────────


class UnknownProvider(KeyError):
    """Raised when a caller requests an unregistered channel or provider id."""


# ── The default-safe predicate ─────────────────────────────────────


def is_test_mode_active(env_var: str = TEST_MODE_ENV_VAR) -> bool:
    """Default-safe: only the literal lowercase ``"false"`` enables real dispatch.

    Every other value — unset, ``"true"``, ``"True"``, ``"FALSE"``, ``"yes"``,
    ``"1"``, ``""`` — resolves to test mode (``True``). This is deliberately
    conservative: the only way to leave the safe default is an exact, explicit
    opt-in, so a typo or an unexpected value can never flip the kit into sending.
    """
    return os.environ.get(env_var, "true") != "false"


# ── The registry ──────────────────────────────────────────────────


class ProviderRegistry:
    """Maps ``(channel, provider_id)`` to a concrete :class:`Provider` factory.

    The registry holds *factories* (zero-arg callables returning a configured
    provider) rather than instances, so each resolution yields a fresh provider
    and per-tenant configuration can be wired in by the factory closure.

    The test-mode gate is enforced inside :meth:`resolve` (and the module-level
    :func:`resolve_provider`), **before** the registry is consulted — that
    ordering is the moat, so it is not optional and not bypassable by registering
    a provider.
    """

    def __init__(self, test_mode_predicate: Optional[TestModePredicate] = None) -> None:
        # channel -> { provider_id -> factory() -> Provider }
        self._channels: Dict[str, Dict[str, Callable[[], Provider]]] = {}
        self._test_mode_predicate: TestModePredicate = (
            test_mode_predicate or is_test_mode_active
        )

    # — registration —

    def register(
        self,
        channel: str,
        provider_id: str,
        factory: Callable[[], Provider],
    ) -> None:
        """Register a provider ``factory`` under ``(channel, provider_id)``."""
        self._channels.setdefault(channel, {})[provider_id] = factory

    def register_class(
        self,
        channel: str,
        provider_id: str,
        provider_cls: Type[Provider],
    ) -> None:
        """Convenience: register a zero-arg-constructible provider class."""
        self.register(channel, provider_id, provider_cls)

    # — introspection —

    def channels(self) -> List[str]:
        """Channels with at least one registered provider."""
        return sorted(self._channels.keys())

    def providers(self, channel: str) -> List[str]:
        """Provider ids registered for ``channel``."""
        if channel not in self._channels:
            raise UnknownProvider(f"Unknown channel: {channel!r}")
        return sorted(self._channels[channel].keys())

    # — the gated resolve —

    def resolve(
        self,
        channel: str,
        provider_id: Optional[str] = None,
    ) -> Provider:
        """Resolve a provider for ``(channel, provider_id?)``, test-mode-first.

        In test mode (the default) returns a
        :class:`~byoi_provider_kit.providers.NullProvider` for ``channel`` and
        never touches the registry — so nothing can dispatch. Out of test mode it
        consults the registry; an unknown channel or provider id raises
        :class:`UnknownProvider`.
        """
        # 1) Default-safe gate FIRST — before the registry is consulted.
        if self._test_mode_predicate():
            return NullProvider(
                channel=channel,
                env_value=os.environ.get(TEST_MODE_ENV_VAR),
            )
        # 2) Gate is open: now (and only now) consult the registry.
        if channel not in self._channels:
            raise UnknownProvider(f"Unknown channel: {channel!r}")
        registry = self._channels[channel]
        if provider_id is None:
            raise UnknownProvider(
                f"A provider_id is required for channel {channel!r} when not in "
                f"test mode (registered: {sorted(registry.keys())})"
            )
        if provider_id not in registry:
            raise UnknownProvider(
                f"Unknown provider for channel {channel!r}: {provider_id!r} "
                f"(registered: {sorted(registry.keys())})"
            )
        return registry[provider_id]()


# ── Module-level default registry + convenience functions ──────────

#: A process-wide default registry. Most callers register on this and use the
#: module-level :func:`resolve_provider`; create your own
#: :class:`ProviderRegistry` if you need isolated registries (e.g. per test).
DEFAULT_REGISTRY = ProviderRegistry()


def register_provider(
    channel: str,
    provider_id: str,
    factory: Callable[[], Provider],
) -> None:
    """Register a provider factory on the module-level :data:`DEFAULT_REGISTRY`."""
    DEFAULT_REGISTRY.register(channel, provider_id, factory)


def resolve_provider(
    channel: str,
    provider_id: Optional[str] = None,
) -> Provider:
    """Resolve from the module-level :data:`DEFAULT_REGISTRY`, test-mode-first.

    In test mode (default), returns a
    :class:`~byoi_provider_kit.providers.NullProvider` and never touches the
    registry. Only the literal env value ``PROVIDER_TEST_MODE='false'`` opens the
    gate to a real, registered provider.
    """
    return DEFAULT_REGISTRY.resolve(channel, provider_id)


def list_channels() -> List[str]:
    """Channels with registered providers on :data:`DEFAULT_REGISTRY`."""
    return DEFAULT_REGISTRY.channels()


def list_providers(channel: str) -> List[str]:
    """Provider ids registered for ``channel`` on :data:`DEFAULT_REGISTRY`."""
    return DEFAULT_REGISTRY.providers(channel)
