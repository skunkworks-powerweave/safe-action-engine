"""safe-action-engine — every external side-effect is fail-closed and test-mode-safe.

A single chokepoint (:class:`SafeActionEngine`) through which any consequential
external side-effect (send / dispatch / publish) must flow. It composes a set of
small MIT primitives (vendored under ``_vendor/``) so that a side-effect is, by
construction: preflight-gated (generic fail-closed gates + per-channel statutory
gates), resolved test-mode-first (real dispatch needs the literal ``"false"``
opt-in), and — when blocked — recorded as a **typed** :class:`SuppressionEvent`,
never silently dropped. Optional deliverability checks (DMARC alignment) and
variant selection (multi-armed bandit) round it out, and :meth:`moat_status`
introspects which substrate-safety invariants are armed.

    from safe_action_engine import SafeActionEngine, Message

See ``docs/MOAT.md`` for the thesis, ``docs/FORKING.md`` to embed it, and
``examples/minimal`` for a runnable in-process demo.
"""
from __future__ import annotations

from .engine import (
    OUTCOME_DISPATCHED,
    OUTCOME_RECORDED,
    OUTCOME_SUPPRESSED,
    PER_CHANNEL_GATES,
    SafeActionEngine,
    SafeActionResult,
    SuppressionEvent,
)

# Re-exported from the vendored primitives so a caller can build the inputs and
# branch on the outputs without reaching into ``_vendor`` directly.
from ._vendor.byoi_provider_kit import (
    TEST_MODE_BLOCKED_CODE,
    TEST_MODE_ENV_VAR,
    Message,
    NullProvider,
    Provider,
    ProviderRegistry,
    Result,
    TransportProvider,
    is_test_mode_active,
)
from ._vendor.multichannel_preflight import ChannelCadenceState
from ._vendor.never_auto_act_guard import SignoffRequired
from ._vendor.outbound_preflight_gates import (
    DISPOSITION_BLOCK,
    DISPOSITION_DEFER,
    DISPOSITION_PASS,
    GateResult,
    PreflightPolicy,
)

__all__ = [
    # the facade
    "SafeActionEngine",
    "SafeActionResult",
    "SuppressionEvent",
    "PER_CHANNEL_GATES",
    "OUTCOME_DISPATCHED",
    "OUTCOME_RECORDED",
    "OUTCOME_SUPPRESSED",
    # inputs you build
    "Message",
    "ProviderRegistry",
    "PreflightPolicy",
    "ChannelCadenceState",
    # provider surface
    "Provider",
    "NullProvider",
    "TransportProvider",
    "Result",
    "is_test_mode_active",
    "TEST_MODE_ENV_VAR",
    "TEST_MODE_BLOCKED_CODE",
    # preflight verdict surface
    "GateResult",
    "DISPOSITION_PASS",
    "DISPOSITION_BLOCK",
    "DISPOSITION_DEFER",
    # sign-off
    "SignoffRequired",
]

__version__ = "1.0.0"
