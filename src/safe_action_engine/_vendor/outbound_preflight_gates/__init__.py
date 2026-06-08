"""outbound-preflight-gates — fail-closed gates for automated outbound actions.

Seven independent gates decide whether a candidate outbound action may fire:

    1. format          — sender + recipient addresses are well-formed
    2. legal_footer    — the required legal footer is present in the body
    3. send_window     — the local time is inside the configured window
    4. do_not_contact  — the entity/recipient is not on the suppression list
    5. recipient_issue — the recipient has no known delivery issue
    6. cadence         — the minimum gap since the last action is honored
    7. idempotency     — the action is not a duplicate

Each gate returns a structured :class:`GateResult` ``{passed, gate, reason,
disposition}``. The defining property is **fail-closed**: when a gate cannot
prove the action is safe — its infrastructure failed, or the caller did not
supply the evidence — it returns block/defer, never pass.

Public API::

    from outbound_preflight_gates import (
        PreflightEngine, PreflightPolicy, GateResult,
        DoNotContactList,
    )

    engine = PreflightEngine(
        PreflightPolicy(timezone_name="America/New_York",
                        send_window_start_hour=6, send_window_end_hour=15,
                        min_cadence_days=7, legal_name="Acme, Inc."),
        dnc_check=DoNotContactList(suppressed_statuses={"existing_relationship"}).evaluate,
    )
    result = engine.preflight(action)   # -> GateResult

Domain-neutral: the legal-footer markers, the send window, the timezone, the
cadence gap, and the suppression rules are all caller-supplied. There is no
network I/O — the do-not-contact check and the clock are injectable seams. The
optional per-channel gates (TCPA-style quiet hours, the 24h customer-care
window, cadence caps, daily anti-spam caps) live in
:mod:`outbound_preflight_gates.channels`.

See ``docs/API.md`` for the full reference and ``examples/minimal`` for a
runnable demo.
"""
from __future__ import annotations

from .channels import (
    ChannelGateResult,
    ChannelReasonCode,
    preflight_linkedin_cadence,
    preflight_social_daily_cap,
    preflight_sms_quiet_hours,
    preflight_whatsapp_window,
)
from .do_not_contact import (
    DELIVERY_ISSUE_EVENT_TYPES,
    DoNotContactList,
    evaluate_delivery_events,
    evaluate_recipient_issue,
)
from .engine import PreflightEngine, PreflightPolicy
from .gates import (
    gate_cadence,
    gate_do_not_contact,
    gate_format,
    gate_idempotency,
    gate_legal_footer,
    gate_recipient_issue,
    gate_send_window,
    has_legal_footer,
    is_in_send_window,
    validate_address_format,
)
from .result import (
    DISPOSITION_BLOCK,
    DISPOSITION_DEFER,
    DISPOSITION_PASS,
    GateResult,
)

__all__ = [
    # Engine + policy + result
    "PreflightEngine",
    "PreflightPolicy",
    "GateResult",
    "DISPOSITION_PASS",
    "DISPOSITION_BLOCK",
    "DISPOSITION_DEFER",
    # Individual gates + predicates
    "gate_format",
    "gate_legal_footer",
    "gate_send_window",
    "gate_do_not_contact",
    "gate_recipient_issue",
    "gate_cadence",
    "gate_idempotency",
    "validate_address_format",
    "has_legal_footer",
    "is_in_send_window",
    # Do-not-contact
    "DoNotContactList",
    "evaluate_recipient_issue",
    "evaluate_delivery_events",
    "DELIVERY_ISSUE_EVENT_TYPES",
    # Per-channel statutory gates
    "ChannelGateResult",
    "ChannelReasonCode",
    "preflight_linkedin_cadence",
    "preflight_whatsapp_window",
    "preflight_sms_quiet_hours",
    "preflight_social_daily_cap",
]

__version__ = "1.0.0"
