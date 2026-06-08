"""Per-channel statutory preflight gates — the same fail-closed discipline.

Where :mod:`outbound_preflight_gates.gates` covers the channel-agnostic seven,
this module adds the channel-specific compliance/cadence rules that govern
non-email outreach. The channel names are generic comms channels, and the
windows are statutory or platform-protective constants you can tune:

* **linkedin** — a minimum cadence gap (default 14 days) between direct messages
  to the same recipient (connection-platform hygiene).
* **whatsapp** — the 24-hour customer-care window: a free-form session message
  is allowed only within 24h of the recipient's last inbound; outside it, a
  pre-approved template (with a non-empty ``template_id``) must be used.
* **sms** — quiet-hours: dispatch is blocked when the recipient's local hour is
  in the ``[QUIET_HOURS_START, QUIET_HOURS_END)`` window (a statutory floor in
  several jurisdictions; defaults to 21:00–08:00 recipient local time).
* **social** — per-platform daily anti-spam caps (defaults: 50/day for two named
  platforms, 30/day otherwise).

Each function returns a :class:`ChannelGateResult` (frozen). The 24h window and
quiet-hours windows are statutory concepts and are kept generic; the exact hours
and day-counts are module constants you may override per deployment.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Mapping, Optional

try:
    from zoneinfo import ZoneInfo  # Python 3.9+
except ImportError:  # pragma: no cover - exercised only on <3.9
    try:
        from backports.zoneinfo import ZoneInfo  # type: ignore
    except ImportError:  # pragma: no cover
        ZoneInfo = None  # type: ignore


# ── Channel names + reason codes ───────────────────────────────────

CHANNEL_LINKEDIN = "linkedin"
CHANNEL_WHATSAPP = "whatsapp"
CHANNEL_SMS = "sms"
CHANNEL_SOCIAL = "social"

VALID_CHANNELS = (CHANNEL_LINKEDIN, CHANNEL_WHATSAPP, CHANNEL_SMS, CHANNEL_SOCIAL)


class ChannelReasonCode:
    """Typed reason codes so consumers can switch on the code, not the prose."""

    PASSED = "passed"
    LINKEDIN_CADENCE = "linkedin_cadence_violation"
    LINKEDIN_QUOTA = "linkedin_quota_exhausted"
    WHATSAPP_NO_INBOUND = "whatsapp_no_inbound"
    WHATSAPP_WINDOW_EXPIRED = "whatsapp_window_expired"
    WHATSAPP_TEMPLATE_ID_MISSING = "whatsapp_template_id_missing"
    SMS_QUIET_HOURS = "sms_quiet_hours_violation"
    SMS_INVALID_TIMEZONE = "sms_invalid_timezone"
    SOCIAL_DAILY_LIMIT = "social_daily_limit"


# ── Tunable statutory / platform-protective constants ──────────────

#: Minimum days between direct messages on the connection channel.
LINKEDIN_CADENCE_DAYS = 14
#: The customer-care window after a recipient's last inbound, in hours.
WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS = 24
#: Quiet hours blocked from this local hour (inclusive).
SMS_QUIET_HOURS_START = 21
#: Quiet hours blocked until this local hour (exclusive).
SMS_QUIET_HOURS_END = 8
#: Per-platform daily caps for the social channel; unknown platforms use the
#: default below. (Two named platforms shown as illustrative caps.)
SOCIAL_DAILY_LIMITS: Mapping[str, int] = {
    "platform_a": 50,
    "platform_b": 100,
}
SOCIAL_DEFAULT_DAILY_LIMIT = 30


# ── Result type ────────────────────────────────────────────────────


@dataclass(frozen=True)
class ChannelGateResult:
    """Outcome of a single per-channel gate.

    Frozen so a verdict cannot be mutated after emission (a per-channel
    decision recorded to an audit trail can be trusted as-emitted).
    """

    passed: bool
    reason: Optional[str] = None
    channel: str = ""
    reason_code: str = ChannelReasonCode.PASSED


# ── Gate implementations ───────────────────────────────────────────


def preflight_linkedin_cadence(
    *,
    last_dispatched_at: Optional[datetime] = None,
    daily_quota_remaining: Optional[int] = None,
    now: Optional[datetime] = None,
) -> ChannelGateResult:
    """Connection-channel cadence cap (default 14 days).

    Blocks if fewer than :data:`LINKEDIN_CADENCE_DAYS` have elapsed since the
    last dispatch to this recipient. A zero/negative ``daily_quota_remaining``
    (if supplied) also fails. First-touch (``last_dispatched_at is None``) is
    always allowed.
    """
    now = now or datetime.now(timezone.utc)
    if last_dispatched_at is not None:
        elapsed = now - last_dispatched_at
        if elapsed < timedelta(days=LINKEDIN_CADENCE_DAYS):
            return ChannelGateResult(
                passed=False,
                reason=(
                    f"{CHANNEL_LINKEDIN} cadence: <{LINKEDIN_CADENCE_DAYS} days "
                    f"since last dispatch ({last_dispatched_at.isoformat()})"
                ),
                channel=CHANNEL_LINKEDIN,
                reason_code=ChannelReasonCode.LINKEDIN_CADENCE,
            )
    if daily_quota_remaining is not None and daily_quota_remaining <= 0:
        return ChannelGateResult(
            passed=False,
            reason=f"daily quota exhausted: {daily_quota_remaining} remaining",
            channel=CHANNEL_LINKEDIN,
            reason_code=ChannelReasonCode.LINKEDIN_QUOTA,
        )
    return ChannelGateResult(passed=True, channel=CHANNEL_LINKEDIN)


def preflight_whatsapp_window(
    *,
    last_inbound_at: Optional[datetime] = None,
    is_template_message: bool = False,
    template_id: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ChannelGateResult:
    """24-hour customer-care window.

    A free-form session message is allowed only if there was an inbound from the
    recipient within the last :data:`WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS` hours.
    Outside that window, only a pre-approved template message may be sent — pass
    ``is_template_message=True`` with a non-empty ``template_id`` to take that
    path (the template-id requirement is enforced here so a missing id fails at
    preflight, not downstream).
    """
    now = now or datetime.now(timezone.utc)
    if is_template_message:
        if not (isinstance(template_id, str) and template_id.strip()):
            return ChannelGateResult(
                passed=False,
                reason=(
                    "is_template_message=True requires a non-empty template_id "
                    "(pre-approved template id)"
                ),
                channel=CHANNEL_WHATSAPP,
                reason_code=ChannelReasonCode.WHATSAPP_TEMPLATE_ID_MISSING,
            )
        return ChannelGateResult(passed=True, channel=CHANNEL_WHATSAPP)
    if last_inbound_at is None:
        return ChannelGateResult(
            passed=False,
            reason=(
                "no recorded inbound — must use a pre-approved template message "
                "outside the 24h customer-care window"
            ),
            channel=CHANNEL_WHATSAPP,
            reason_code=ChannelReasonCode.WHATSAPP_NO_INBOUND,
        )
    if now - last_inbound_at > timedelta(hours=WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS):
        return ChannelGateResult(
            passed=False,
            reason=(
                f"24h customer-care window expired (last inbound "
                f"{last_inbound_at.isoformat()})"
            ),
            channel=CHANNEL_WHATSAPP,
            reason_code=ChannelReasonCode.WHATSAPP_WINDOW_EXPIRED,
        )
    return ChannelGateResult(passed=True, channel=CHANNEL_WHATSAPP)


def preflight_sms_quiet_hours(
    *,
    recipient_timezone: str,
    recipient_local_now: Optional[datetime] = None,
    utc_now: Optional[datetime] = None,
) -> ChannelGateResult:
    """Quiet-hours gate (statutory floor in several jurisdictions).

    Blocks dispatch when the recipient's local hour is in
    ``[SMS_QUIET_HOURS_START, SMS_QUIET_HOURS_END)``. ``recipient_timezone`` is
    required (a non-empty IANA name like ``"America/New_York"``). If
    ``recipient_local_now`` is not supplied it is computed from ``utc_now``
    (default: now) plus the timezone.

    FAIL-CLOSED: a missing/invalid timezone, or an interpreter without
    ``zoneinfo`` and no explicit local time, fails the gate rather than guessing.
    """
    if not (isinstance(recipient_timezone, str) and recipient_timezone.strip()):
        return ChannelGateResult(
            passed=False,
            reason=(
                "recipient_timezone is required (IANA name like "
                "'America/New_York'); cannot evaluate quiet-hours"
            ),
            channel=CHANNEL_SMS,
            reason_code=ChannelReasonCode.SMS_INVALID_TIMEZONE,
        )
    if recipient_local_now is None:
        if ZoneInfo is None:
            return ChannelGateResult(
                passed=False,
                reason=(
                    "zoneinfo unavailable on this interpreter; pass "
                    "recipient_local_now explicitly"
                ),
                channel=CHANNEL_SMS,
                reason_code=ChannelReasonCode.SMS_INVALID_TIMEZONE,
            )
        try:
            tz = ZoneInfo(recipient_timezone)
        except Exception:
            return ChannelGateResult(
                passed=False,
                reason=(
                    f"recipient_timezone {recipient_timezone!r} is not a valid "
                    "IANA timezone identifier"
                ),
                channel=CHANNEL_SMS,
                reason_code=ChannelReasonCode.SMS_INVALID_TIMEZONE,
            )
        base = utc_now or datetime.now(timezone.utc)
        if base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        recipient_local_now = base.astimezone(tz)
    hour = recipient_local_now.hour
    if hour >= SMS_QUIET_HOURS_START or hour < SMS_QUIET_HOURS_END:
        return ChannelGateResult(
            passed=False,
            reason=(
                f"quiet-hours violation — recipient local time "
                f"{hour:02d}:00 in {recipient_timezone}"
            ),
            channel=CHANNEL_SMS,
            reason_code=ChannelReasonCode.SMS_QUIET_HOURS,
        )
    return ChannelGateResult(passed=True, channel=CHANNEL_SMS)


def preflight_social_daily_cap(
    *,
    platform: str,
    daily_dispatch_count: int,
) -> ChannelGateResult:
    """Per-platform daily anti-spam cap.

    Named platforms use :data:`SOCIAL_DAILY_LIMITS`; unknown platforms use
    :data:`SOCIAL_DEFAULT_DAILY_LIMIT`. An empty ``platform`` raises
    ``ValueError`` — virtually always a caller bug (a forgotten field), and a
    silent fallback to the default cap would hide it.
    """
    if not (isinstance(platform, str) and platform.strip()):
        raise ValueError(
            "preflight_social_daily_cap: 'platform' must be a non-empty string; "
            "empty/None is rejected to surface caller bugs that would otherwise "
            "fall back silently to the default cap."
        )
    limit = SOCIAL_DAILY_LIMITS.get(platform.lower(), SOCIAL_DEFAULT_DAILY_LIMIT)
    if daily_dispatch_count >= limit:
        return ChannelGateResult(
            passed=False,
            reason=(
                f"daily limit {limit} reached on {platform} "
                f"(count={daily_dispatch_count})"
            ),
            channel=CHANNEL_SOCIAL,
            reason_code=ChannelReasonCode.SOCIAL_DAILY_LIMIT,
        )
    return ChannelGateResult(passed=True, channel=CHANNEL_SOCIAL)
