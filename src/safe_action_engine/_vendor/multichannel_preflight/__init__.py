"""multichannel-preflight — per-channel outbound compliance gates.

Four statutory/platform-compliance gates, one per outbound channel, that a
caller clears *before* dispatching an outbound action to a recipient:

    from multichannel_preflight import (
        preflight_linkedin, preflight_whatsapp, preflight_sms, preflight_social_dm,
        PreflightResult, PreflightReasonCode,
        ChannelCadenceState, VALID_CHANNELS, InvalidChannelConfig,
        OutboundAction, OutboundDispatcher, DispatchOutcome, RequestsTransport,
    )

The gate logic, fail-closed defaults, statutory windows, and reason codes are
pure standard library and import on bare Python 3.9 with no third-party
dependencies. Any network I/O lives behind the injectable ``transport`` seam
on :class:`OutboundDispatcher`, which defaults to ``None`` (dry-run/record).

Domain-neutral: there is no email/CRM/campaign vocabulary. The generic channel
names and statutory concepts (TCPA quiet hours, the WhatsApp 24h window) are
channel facts; the cadence windows, quiet-hour bounds, and per-platform caps
are caller-overridable. See ``docs/API.md`` and ``examples/minimal``.
"""
from __future__ import annotations

from .dispatch import (
    DispatchOutcome,
    OutboundAction,
    OutboundDispatcher,
    RequestsTransport,
    Transport,
)
from .gates import (
    LINKEDIN_CADENCE_DAYS,
    SMS_QUIET_HOURS_END,
    SMS_QUIET_HOURS_START,
    SOCIAL_DM_DAILY_LIMITS,
    SOCIAL_DM_DEFAULT_DAILY_LIMIT,
    WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS,
    PreflightReasonCode,
    PreflightResult,
    preflight_linkedin,
    preflight_sms,
    preflight_social_dm,
    preflight_whatsapp,
)
from .models import VALID_CHANNELS, ChannelCadenceState, InvalidChannelConfig

__all__ = [
    # gates
    "preflight_linkedin",
    "preflight_whatsapp",
    "preflight_sms",
    "preflight_social_dm",
    "PreflightResult",
    "PreflightReasonCode",
    # constants (caller-overridable defaults)
    "LINKEDIN_CADENCE_DAYS",
    "WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS",
    "SMS_QUIET_HOURS_START",
    "SMS_QUIET_HOURS_END",
    "SOCIAL_DM_DAILY_LIMITS",
    "SOCIAL_DM_DEFAULT_DAILY_LIMIT",
    # models
    "ChannelCadenceState",
    "VALID_CHANNELS",
    "InvalidChannelConfig",
    # transport seam
    "OutboundAction",
    "OutboundDispatcher",
    "DispatchOutcome",
    "Transport",
    "RequestsTransport",
]

__version__ = "1.0.0"
