"""The seven preflight gates — each fail-closed, each independently usable.

Every function here takes a candidate outbound action plus the small slice of
config or state it needs, and returns a :class:`~outbound_preflight_gates.result.GateResult`.
Used directly, each gate is a one-call check; composed in order, they are the
:class:`~outbound_preflight_gates.engine.PreflightEngine`.

The non-negotiable property is **fail-closed**: when a gate cannot *prove* the
action is safe — its infrastructure errored, or the caller did not supply the
evidence the gate needs — it returns a failing verdict (block or defer), never a
pass. Three gates encode this explicitly:

* :func:`gate_send_window` — if the timezone library or config is unavailable,
  the action is treated as *outside* the window (defer), not inside it.
* :func:`gate_do_not_contact` — if the do-not-contact check raises, the entity
  is treated as suppressed (defer), not contactable.
* :func:`gate_cadence` — if the caller did not hydrate the last-action date (and
  did not assert they checked it), the gate defers; it will not assume "never
  contacted before".

There is no domain vocabulary: the legal-footer markers, the send window, the
timezone, and the cadence gap are all caller-supplied configuration.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any, Mapping, Optional, Sequence, Tuple

from .result import GateResult

logger = logging.getLogger("outbound_preflight_gates.gates")


# ── Gate names (stable identifiers used in verdicts + audit logs) ──
GATE_FORMAT = "format"
GATE_LEGAL_FOOTER = "legal_footer"
GATE_SEND_WINDOW = "send_window"
GATE_DO_NOT_CONTACT = "do_not_contact"
GATE_RECIPIENT_ISSUE = "recipient_issue"
GATE_CADENCE = "cadence"
GATE_IDEMPOTENCY = "idempotency"


# ── Gate 1: address format ─────────────────────────────────────────
#
# Deliberately conservative: no spaces, a single local part, a domain, and a
# TLD of >= 2 letters. Rejects malformed addresses before they ever reach a
# transport. (This exact pattern is battle-tested in a high-volume sender.)
_ADDRESS_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def validate_address_format(address: str) -> bool:
    """Validate a recipient/sender address. No spaces, single ``@``, valid TLD.

    Returns ``True`` for a well-formed address; ``False`` for anything missing
    an ``@``, containing a space, or without a dotted TLD of two or more
    letters. This is the pure predicate behind :func:`gate_format`.
    """
    if not address or not isinstance(address, str):
        return False
    address = address.strip()
    if " " in address:
        return False
    return bool(_ADDRESS_RE.match(address))


def gate_format(action: Mapping[str, Any]) -> GateResult:
    """Gate 1 — both the sender and recipient addresses must be well-formed.

    ``action`` keys consulted: ``sender_address``, ``recipient_address``.
    A malformed address is a hard **block** (fix the action).
    """
    sender = (action.get("sender_address") or "").strip()
    recipient = (action.get("recipient_address") or "").strip()
    if not validate_address_format(sender):
        return GateResult.block(GATE_FORMAT, f"invalid sender: {sender}")
    if not validate_address_format(recipient):
        return GateResult.block(GATE_FORMAT, f"invalid recipient: {recipient}")
    return GateResult.ok(GATE_FORMAT)


# ── Gate 2: legal footer presence ──────────────────────────────────


def has_legal_footer(
    body: str,
    *,
    legal_name: str = "",
    mailing_address: str = "",
    unsubscribe_marker: str = "unsubscribe",
) -> bool:
    """Check that a rendered body contains the required legal-footer markers.

    This is the generic form of a CAN-SPAM-style footer presence check, but
    every marker is caller-supplied:

    * if ``legal_name`` is configured and present in the body, the footer is
      considered present;
    * otherwise the body must contain the ``unsubscribe_marker`` *and* either
      the configured ``mailing_address`` or, if none is configured, an ``@``
      (a contact address of some kind).

    Returns ``False`` for an empty body.
    """
    if not body:
        return False
    if legal_name and legal_name in body:
        return True
    has_unsub = unsubscribe_marker.lower() in body.lower()
    has_address = mailing_address in body if mailing_address else "@" in body
    return has_unsub and has_address


def gate_legal_footer(
    action: Mapping[str, Any],
    *,
    legal_name: str = "",
    mailing_address: str = "",
    unsubscribe_marker: str = "unsubscribe",
) -> GateResult:
    """Gate 2 — every outbound body must carry the caller's legal footer.

    ``action`` key consulted: ``body``. The footer markers (legal name,
    mailing address, unsubscribe text) are supplied by the caller — this gate
    encodes the *requirement*, not any particular jurisdiction's wording. A
    missing footer is a hard **block**.
    """
    body = action.get("body") or ""
    if not has_legal_footer(
        body,
        legal_name=legal_name,
        mailing_address=mailing_address,
        unsubscribe_marker=unsubscribe_marker,
    ):
        return GateResult.block(GATE_LEGAL_FOOTER, "missing required legal footer")
    return GateResult.ok(GATE_LEGAL_FOOTER)


# ── Gate 3: send window (FAIL-CLOSED) ──────────────────────────────


def _load_zoneinfo():
    """Import ``ZoneInfo`` from the stdlib, falling back to the backport.

    Raised exceptions are intentionally allowed to propagate to the caller so
    the send-window gate can fail *closed* on any timezone-infrastructure error.
    """
    try:
        from zoneinfo import ZoneInfo  # Python 3.9+
    except ImportError:  # pragma: no cover - exercised only on <3.9
        from backports.zoneinfo import ZoneInfo  # type: ignore
    return ZoneInfo


def is_in_send_window(
    *,
    timezone_name: str,
    start_hour: int,
    end_hour: int,
    now: Optional[datetime] = None,
) -> bool:
    """Is the current local time within ``[start_hour, end_hour)``?

    FAIL-CLOSED: if the timezone library or the timezone name is unavailable,
    this returns ``False`` so the caller defers the action rather than silently
    sending outside the configured window. Sending out-of-hours can breach
    statutory send-window rules in regulated jurisdictions, so an infrastructure
    failure must never read as "inside the window".

    ``now`` may be injected (a timezone-aware datetime) for testing; otherwise
    the current time in ``timezone_name`` is used.
    """
    try:
        if now is not None:
            now_local = now
        else:
            zone_info = _load_zoneinfo()
            tz = zone_info(timezone_name)
            now_local = datetime.now(tz)
        return start_hour <= now_local.hour < end_hour
    except Exception as exc:  # noqa: BLE001 — fail-closed on ANY infra error
        logger.error(
            "is_in_send_window: failing CLOSED on infra error "
            "(timezone=%s, window=%s-%s): %s",
            timezone_name,
            start_hour,
            end_hour,
            exc,
        )
        return False  # fail-closed: defer dispatch on infra failure


def gate_send_window(
    *,
    timezone_name: str,
    start_hour: int,
    end_hour: int,
    now: Optional[datetime] = None,
) -> GateResult:
    """Gate 3 — the action may only fire inside the configured local window.

    The window (``timezone_name``, ``start_hour``, ``end_hour``) is supplied by
    the caller. Outside the window — or on any timezone-infrastructure failure —
    the gate **defers** (retry later). This is one of the three fail-closed
    gates: an error reads as "outside the window", never "inside".
    """
    if not is_in_send_window(
        timezone_name=timezone_name,
        start_hour=start_hour,
        end_hour=end_hour,
        now=now,
    ):
        return GateResult.defer(
            GATE_SEND_WINDOW,
            f"outside send window {start_hour}-{end_hour} ({timezone_name})",
        )
    return GateResult.ok(GATE_SEND_WINDOW)


# ── Gate 4: do-not-contact (FAIL-CLOSED) ───────────────────────────
#
#: Type of an injectable do-not-contact check:
#:   (entity, recipient) -> (blocked: bool, reasons: list[str])
DoNotContactCheck = Any  # Callable[[Mapping, Mapping], Tuple[bool, Sequence[str]]]


def gate_do_not_contact(
    action: Mapping[str, Any],
    *,
    dnc_check: Optional[DoNotContactCheck] = None,
) -> GateResult:
    """Gate 4 — the entity/recipient must not be on the do-not-contact list.

    ``dnc_check`` is an injectable callable ``(entity, recipient) -> (blocked,
    reasons)`` — typically :meth:`DoNotContactList.evaluate`. ``action`` keys
    consulted: ``entity``, ``recipient``.

    FAIL-CLOSED: if no check is supplied, or the check raises, the entity is
    treated as suppressed and the gate **defers** with reason
    ``do_not_contact_check_unavailable`` — it never assumes "contactable". A
    do-not-contact rule is a hard guardrail; silent degradation would breach it.
    """
    if dnc_check is None:
        # No check wired => we cannot prove the recipient is contactable.
        return GateResult.defer(
            GATE_DO_NOT_CONTACT,
            "do_not_contact_check_unavailable: no check configured",
        )
    entity = action.get("entity") or {}
    recipient = action.get("recipient") or {}
    try:
        blocked, reasons = dnc_check(entity, recipient)
    except Exception as exc:  # noqa: BLE001 — fail-closed: treat as suppressed
        logger.error(
            "gate_do_not_contact: failing CLOSED on do-not-contact check "
            "failure: %s",
            exc,
        )
        return GateResult.defer(
            GATE_DO_NOT_CONTACT,
            "do_not_contact_check_unavailable",
        )
    if blocked:
        joined = ", ".join(reasons) if reasons else "suppressed"
        return GateResult.block(GATE_DO_NOT_CONTACT, f"entity suppressed: {joined}")
    return GateResult.ok(GATE_DO_NOT_CONTACT)


# ── Gate 5: recipient issue ─────────────────────────────────────────


def gate_recipient_issue(action: Mapping[str, Any]) -> GateResult:
    """Gate 5 — a recipient with a known delivery issue must not be contacted.

    A recipient previously flagged (hard bounce, complaint, opt-out/unsubscribe,
    blocked, invalid) is excluded from all future actions. ``action`` key
    consulted: ``recipient`` (its truthy ``issue``/``has_issue`` marker, with an
    optional ``issue_type``). A flagged recipient is a hard **block**.
    """
    recipient = action.get("recipient") or {}
    if recipient.get("issue") is True or recipient.get("has_issue") is True:
        issue_type = recipient.get("issue_type") or "unknown issue"
        return GateResult.block(GATE_RECIPIENT_ISSUE, str(issue_type))
    return GateResult.ok(GATE_RECIPIENT_ISSUE)


# ── Gate 6: minimum cadence gap (FAIL-CLOSED) ──────────────────────


def _coerce_date(value: Any) -> Optional[date]:
    """Coerce a date / datetime / ISO-8601 string to a ``date`` (or ``None``)."""
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except Exception:
            return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def gate_cadence(
    action: Mapping[str, Any],
    *,
    min_gap_days: int,
    today: Optional[date] = None,
) -> GateResult:
    """Gate 6 — enforce a minimum gap since the recipient's last action.

    The caller must demonstrably have checked cadence by providing EITHER:

    * ``last_action_date`` — a ``date`` / ``datetime`` / ISO string, or ``None``
      to assert "never contacted before"; OR
    * ``cadence_checked: True`` — an assertion that cross-channel history was
      hydrated elsewhere.

    FAIL-CLOSED: if neither key is present, the gate cannot prove the
    minimum-gap rule is honored, so it **defers** with
    ``cadence_not_hydrated`` rather than assuming the recipient has never been
    contacted. When ``last_action_date`` is present and the elapsed days are
    below ``min_gap_days``, the gate defers (retry after the gap elapses).
    """
    today = today or date.today()
    has_last_action_key = "last_action_date" in action
    cadence_checked = bool(action.get("cadence_checked"))
    if not has_last_action_key and not cadence_checked:
        logger.error(
            "gate_cadence: caller did not hydrate last_action_date or assert "
            "cadence_checked=True; failing CLOSED (recipient=%s).",
            (action.get("recipient_address") or "<unknown>"),
        )
        return GateResult.defer(
            GATE_CADENCE,
            "cadence_not_hydrated: caller must provide last_action_date "
            "(None if never contacted) or cadence_checked=True",
        )

    last_action = _coerce_date(action.get("last_action_date"))
    if last_action is not None:
        days = (today - last_action).days
        if days < min_gap_days:
            return GateResult.defer(
                GATE_CADENCE,
                f"contacted {days} days ago (min {min_gap_days})",
            )
    return GateResult.ok(GATE_CADENCE)


# ── Gate 7: idempotency ─────────────────────────────────────────────


def gate_idempotency(action: Mapping[str, Any]) -> GateResult:
    """Gate 7 — reject a duplicate action.

    The caller pre-computes duplication (a ``(sender, recipient, touch)`` dedup
    upstream, say) and sets ``action["duplicate"] = True`` when this action has
    already been recorded. A duplicate is a hard **block** so the same action is
    never dispatched twice.
    """
    if action.get("duplicate") is True:
        return GateResult.block(GATE_IDEMPOTENCY, "duplicate action")
    return GateResult.ok(GATE_IDEMPOTENCY)
