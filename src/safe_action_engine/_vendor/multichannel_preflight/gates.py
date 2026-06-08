"""Per-channel outbound preflight gates — pure standard library.

Four statutory/platform-compliance gates, one per outbound channel, that a
caller must clear *before* an outbound action is dispatched to a recipient:

- **LinkedIn** — a configurable cadence gap (default 14 days) since the last
  dispatch to this recipient on this channel.
- **WhatsApp** — the 24-hour customer-care window. A free-form session message
  is allowed only if there was an inbound from the recipient within the last
  24 hours; outside that window the caller must send a pre-approved template
  message, which requires a non-empty ``template_id``.
- **SMS** — TCPA-style quiet hours: dispatch is blocked when the recipient's
  *local* hour is in ``[QUIET_HOURS_START, QUIET_HOURS_END)`` (default
  21:00 → 08:00). The local hour is derived from the recipient's IANA
  timezone via :mod:`zoneinfo`; an invalid/missing timezone fails the gate
  with a typed reason code rather than silently passing.
- **Social DM** — per-platform anti-spam daily send caps (default: twitter/x
  50, instagram 100, everything else 30 per day).

Each gate returns a frozen :class:`PreflightResult` (``passed``, ``reason``,
``channel``, ``reason_code``). ``passed`` is the only thing a caller must read
to decide whether to proceed; ``reason_code`` is the typed counterpart of the
free-form ``reason`` so downstream consumers can branch/group on the code.

Domain-neutral: there is no email/CRM/campaign vocabulary here. The generic
channel names (``email`` aside, ``linkedin`` / ``whatsapp`` / ``sms`` /
``social_dm``) and the statutory concepts (TCPA quiet hours, the WhatsApp
24-hour window) are channel facts, not a business domain. The cadence windows,
quiet-hour bounds, and per-platform caps are module constants you can override
per call (see :func:`preflight_linkedin` / :func:`preflight_sms` and the
``daily_limits`` argument of :func:`preflight_social_dm`).

Runs on bare Python 3.9 with no third-party dependencies.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Mapping, Optional

try:  # pragma: no cover - py>=3.9 has zoneinfo in the stdlib
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - defensive for stripped builds
    ZoneInfo = None  # type: ignore[assignment]

from .models import ChannelCadenceState


# ── Reason codes ───────────────────────────────────────────────────────


class PreflightReasonCode:
    """Enum-like typed reason codes.

    Downstream consumers should switch on the code instead of pattern-matching
    the free-form ``reason`` string.
    """

    PASSED = "passed"
    LINKEDIN_CADENCE = "linkedin_cadence_violation"
    LINKEDIN_QUOTA = "linkedin_quota_exhausted"
    WHATSAPP_NO_INBOUND = "whatsapp_no_inbound"
    WHATSAPP_WINDOW_EXPIRED = "whatsapp_window_expired"
    WHATSAPP_TEMPLATE_ID_MISSING = "whatsapp_template_id_missing"
    SMS_QUIET_HOURS = "sms_quiet_hours_violation"
    SMS_INVALID_TIMEZONE = "sms_invalid_timezone"
    SOCIAL_DM_DAILY_LIMIT = "social_dm_daily_limit"


# ── Result type ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PreflightResult:
    """Outcome of a single per-channel preflight gate.

    ``passed=True`` means the gate cleared and downstream dispatch may proceed.
    ``reason`` carries a short human-readable explanation when the gate fails
    (useful for audit logs and operator hints). ``reason_code`` is the typed
    counterpart for switching/grouping.

    Frozen at the dataclass layer so callers cannot mutate a result after it
    has been emitted — no audit-trail tampering by accidental field
    reassignment.
    """

    passed: bool
    reason: Optional[str] = None
    channel: str = ""
    reason_code: str = PreflightReasonCode.PASSED


# ── Default statutory / platform constants ─────────────────────────────


#: Minimum gap (days) between two outbound dispatches on the LinkedIn channel.
LINKEDIN_CADENCE_DAYS = 14
#: WhatsApp Business customer-care window (hours) for free-form session messages.
WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS = 24
#: Recipient-local hour from which SMS dispatch is blocked (inclusive).
SMS_QUIET_HOURS_START = 21
#: Recipient-local hour until which SMS dispatch is blocked (exclusive).
SMS_QUIET_HOURS_END = 8
#: Per-platform daily anti-spam send caps for the social-DM channel.
SOCIAL_DM_DAILY_LIMITS: Mapping[str, int] = {
    "twitter": 50,
    "x": 50,
    "instagram": 100,
}
#: Daily send cap for any social platform not listed in ``SOCIAL_DM_DAILY_LIMITS``.
SOCIAL_DM_DEFAULT_DAILY_LIMIT = 30


# ── Gate implementations ───────────────────────────────────────────────


def preflight_linkedin(
    recipient_id: str,
    cadence_state: Optional[ChannelCadenceState],
    provider_capability_flags: Optional[Mapping[str, object]] = None,
    now: Optional[datetime] = None,
    *,
    cadence_days: int = LINKEDIN_CADENCE_DAYS,
) -> PreflightResult:
    """LinkedIn: cadence cap (default 14 days) since the last dispatch.

    Provider ``capability_flags`` may carry a quota indicator
    (``daily_dm_quota_remaining``); a zero/negative remaining quota fails the
    gate. The cadence gap is the primary check: if ``cadence_state`` records a
    dispatch fewer than ``cadence_days`` ago, the gate defers.
    """
    flags = provider_capability_flags or {}
    now = now or datetime.now(timezone.utc)
    if cadence_state is not None:
        elapsed = now - cadence_state.last_dispatched_at
        if elapsed < timedelta(days=cadence_days):
            return PreflightResult(
                passed=False,
                reason=(
                    f"LinkedIn cadence: <{cadence_days} days since last "
                    f"dispatch ({cadence_state.last_dispatched_at.isoformat()})"
                ),
                channel="linkedin",
                reason_code=PreflightReasonCode.LINKEDIN_CADENCE,
            )
    quota_remaining = flags.get("daily_dm_quota_remaining")
    if quota_remaining is not None and quota_remaining <= 0:
        return PreflightResult(
            passed=False,
            reason=f"LinkedIn provider quota exhausted: {quota_remaining} remaining",
            channel="linkedin",
            reason_code=PreflightReasonCode.LINKEDIN_QUOTA,
        )
    return PreflightResult(passed=True, channel="linkedin")


def preflight_whatsapp(
    recipient_id: str,
    cadence_state: Optional[ChannelCadenceState] = None,
    last_inbound_at: Optional[datetime] = None,
    is_template_message: bool = False,
    template_id: Optional[str] = None,
    now: Optional[datetime] = None,
    *,
    window_hours: int = WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS,
) -> PreflightResult:
    """WhatsApp: 24h customer-care window.

    The WhatsApp Business API allows a free-form session message only if there
    was an inbound message from the recipient within the last
    ``window_hours`` (default 24). Outside that window, only pre-approved
    template messages may be sent. Pass ``is_template_message=True`` (with a
    non-empty ``template_id``) to bypass the window check.

    ``cadence_state`` is accepted for call-site uniformity with the other
    gates but is intentionally NOT consulted: the WhatsApp window is governed
    by ``last_inbound_at``, not by send cadence.

    When ``is_template_message=True`` the gate REQUIRES ``template_id`` to be a
    non-empty string. (Keeping that check here rather than downstream means a
    missing template id fails *at preflight* and is correctly attributed,
    instead of passing preflight and failing at dispatch.)
    """
    # cadence_state intentionally unused — WhatsApp windowing keys off inbound time.
    _ = cadence_state
    now = now or datetime.now(timezone.utc)
    if is_template_message:
        if not (isinstance(template_id, str) and template_id.strip()):
            return PreflightResult(
                passed=False,
                reason=(
                    "WhatsApp: is_template_message=True requires a non-empty "
                    "template_id (pre-approved template ID)"
                ),
                channel="whatsapp",
                reason_code=PreflightReasonCode.WHATSAPP_TEMPLATE_ID_MISSING,
            )
        return PreflightResult(passed=True, channel="whatsapp")
    if last_inbound_at is None:
        return PreflightResult(
            passed=False,
            reason=(
                "WhatsApp: no recorded inbound message — must use a pre-approved "
                "template message outside the 24h customer-care window"
            ),
            channel="whatsapp",
            reason_code=PreflightReasonCode.WHATSAPP_NO_INBOUND,
        )
    if now - last_inbound_at > timedelta(hours=window_hours):
        return PreflightResult(
            passed=False,
            reason=(
                f"WhatsApp: {window_hours}h customer-care window expired (last "
                f"inbound {last_inbound_at.isoformat()})"
            ),
            channel="whatsapp",
            reason_code=PreflightReasonCode.WHATSAPP_WINDOW_EXPIRED,
        )
    return PreflightResult(passed=True, channel="whatsapp")


def preflight_sms(
    recipient_id: str,
    recipient_timezone: str,
    recipient_local_now: Optional[datetime] = None,
    *,
    utc_now: Optional[datetime] = None,
    quiet_hours_start: int = SMS_QUIET_HOURS_START,
    quiet_hours_end: int = SMS_QUIET_HOURS_END,
) -> PreflightResult:
    """SMS: TCPA-style quiet hours.

    Blocks dispatch when the recipient's local hour is in the
    ``[quiet_hours_start, quiet_hours_end)`` window (default 21:00 → 08:00).

    ``recipient_timezone`` is required (a non-empty IANA name like
    ``America/New_York``). If ``recipient_local_now`` is not supplied, it is
    computed internally from ``utc_now`` (defaulting to UTC now) plus the IANA
    timezone. Callers that already hold the converted local datetime can pass
    ``recipient_local_now`` directly; the conversion then happens at most once.

    An empty/invalid timezone fails the gate with
    ``SMS_INVALID_TIMEZONE`` — it never silently passes.
    """
    if not (isinstance(recipient_timezone, str) and recipient_timezone.strip()):
        return PreflightResult(
            passed=False,
            reason=(
                "SMS: recipient_timezone is required (IANA name like "
                "'America/New_York'); cannot evaluate TCPA quiet-hours"
            ),
            channel="sms",
            reason_code=PreflightReasonCode.SMS_INVALID_TIMEZONE,
        )
    if recipient_local_now is None:
        if ZoneInfo is None:
            return PreflightResult(
                passed=False,
                reason=(
                    "SMS: zoneinfo unavailable on this interpreter; pass "
                    "recipient_local_now explicitly"
                ),
                channel="sms",
                reason_code=PreflightReasonCode.SMS_INVALID_TIMEZONE,
            )
        try:
            tz = ZoneInfo(recipient_timezone)
        except Exception:
            return PreflightResult(
                passed=False,
                reason=(
                    f"SMS: recipient_timezone {recipient_timezone!r} is not a "
                    "valid IANA timezone identifier"
                ),
                channel="sms",
                reason_code=PreflightReasonCode.SMS_INVALID_TIMEZONE,
            )
        base = utc_now or datetime.now(timezone.utc)
        if base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        recipient_local_now = base.astimezone(tz)
    hour = recipient_local_now.hour
    if hour >= quiet_hours_start or hour < quiet_hours_end:
        return PreflightResult(
            passed=False,
            reason=(
                f"SMS: TCPA quiet-hours violation — recipient local time "
                f"{hour:02d}:00 in {recipient_timezone}"
            ),
            channel="sms",
            reason_code=PreflightReasonCode.SMS_QUIET_HOURS,
        )
    return PreflightResult(passed=True, channel="sms")


def preflight_social_dm(
    recipient_id: str,
    cadence_state: Optional[ChannelCadenceState],
    platform: str,
    daily_dispatch_count: int,
    *,
    daily_limits: Optional[Mapping[str, int]] = None,
    default_daily_limit: int = SOCIAL_DM_DEFAULT_DAILY_LIMIT,
) -> PreflightResult:
    """Social DM: per-platform daily anti-spam limits.

    Default caps: twitter/x 50, instagram 100, every other platform 30 per day.
    Override ``daily_limits`` (a platform→cap mapping) and/or
    ``default_daily_limit`` to supply your own caps.

    An empty/blank ``platform`` raises ``ValueError`` rather than silently
    falling back to the default cap — an empty platform is virtually always a
    caller bug (a field that was never populated), and the silent fallback
    hides it.
    """
    if not (isinstance(platform, str) and platform.strip()):
        raise ValueError(
            "preflight_social_dm: 'platform' must be a non-empty string "
            "(e.g. 'twitter', 'instagram'); empty/None is rejected to surface "
            "caller bugs that would otherwise fall back silently to the "
            "default daily cap."
        )
    limits = daily_limits if daily_limits is not None else SOCIAL_DM_DAILY_LIMITS
    limit = limits.get(platform.lower(), default_daily_limit)
    if daily_dispatch_count >= limit:
        return PreflightResult(
            passed=False,
            reason=(
                f"Social DM: daily limit {limit} reached on {platform} "
                f"(count={daily_dispatch_count})"
            ),
            channel="social_dm",
            reason_code=PreflightReasonCode.SOCIAL_DM_DAILY_LIMIT,
        )
    return PreflightResult(passed=True, channel="social_dm")
