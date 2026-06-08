"""byoi-provider-kit — a default-safe bring-your-own-integration provider pattern.

A tiny, dependency-free kit for wiring pluggable outbound integrations behind a
single safety invariant: **nothing dispatches unless an explicit opt-in is set,
and a suppressed attempt is always a typed, auditable result — never a silent
drop and never an exception.**

Public API:

    from byoi_provider_kit import (
        # gate + registry
        is_test_mode_active, resolve_provider, register_provider,
        list_channels, list_providers, ProviderRegistry, DEFAULT_REGISTRY,
        UnknownProvider,
        # providers
        Provider, NullProvider, TransportProvider, TransportSendOutcome,
        ProviderError, ProviderUnavailable, ProviderRateLimited,
        TEST_MODE_ENV_VAR,
        # records
        Message, Result, VALID_CHANNELS, VALID_RESULT_STATUSES,
        TEST_MODE_BLOCKED_CODE,
    )

Domain-neutral: channels (``email`` / ``linkedin`` / ``whatsapp`` / ``sms`` /
``social``) are generic, vendors are not named, and the only network IO is behind
an injectable transport seam (default ``None`` → dry-run). The package imports on
bare Python 3.9 with no third-party dependencies. See ``docs/API.md``,
``docs/MOAT.md``, and ``examples/minimal``.
"""
from __future__ import annotations

from .models import (
    TEST_MODE_BLOCKED_CODE,
    VALID_CHANNELS,
    VALID_RESULT_STATUSES,
    Message,
    Result,
)
from .providers import (
    TEST_MODE_ENV_VAR,
    NullProvider,
    Provider,
    ProviderError,
    ProviderRateLimited,
    ProviderUnavailable,
    TransportProvider,
    TransportSendOutcome,
)
from .registry import (
    DEFAULT_REGISTRY,
    ProviderRegistry,
    UnknownProvider,
    is_test_mode_active,
    list_channels,
    list_providers,
    register_provider,
    resolve_provider,
)

__all__ = [
    # gate + registry
    "is_test_mode_active",
    "resolve_provider",
    "register_provider",
    "list_channels",
    "list_providers",
    "ProviderRegistry",
    "DEFAULT_REGISTRY",
    "UnknownProvider",
    # providers
    "Provider",
    "NullProvider",
    "TransportProvider",
    "TransportSendOutcome",
    "ProviderError",
    "ProviderUnavailable",
    "ProviderRateLimited",
    "TEST_MODE_ENV_VAR",
    # records
    "Message",
    "Result",
    "VALID_CHANNELS",
    "VALID_RESULT_STATUSES",
    "TEST_MODE_BLOCKED_CODE",
]

__version__ = "1.0.0"
