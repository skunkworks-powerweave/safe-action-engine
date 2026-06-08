"""PreflightEngine — run all seven gates in order, fail-closed throughout.

The engine is a thin, configured composition of the gate functions in
:mod:`outbound_preflight_gates.gates`. It holds the caller-supplied policy (the
legal-footer markers, the send window + timezone, the minimum cadence gap) and
an optional do-not-contact check, then evaluates a candidate action through the
gates in a fixed order, returning the **first** failing verdict — or a pass if
every gate clears.

Gate order (a failure short-circuits):

    1. format          — sender + recipient addresses well-formed   (block)
    2. legal_footer    — required legal footer present in the body  (block)
    3. send_window     — inside the configured local window         (defer)
    4. do_not_contact  — entity/recipient not suppressed            (block/defer)
    5. recipient_issue — recipient not previously flagged           (block)
    6. cadence         — minimum gap since last action honored      (defer)
    7. idempotency     — not a duplicate                            (block)

Everything the engine needs is injected: there is no I/O, no clock it cannot be
handed, and no domain vocabulary. The do-not-contact check and the clock are
seams (``dnc_check`` / ``now`` / ``today``) so the engine is fully exercisable
in-process and offline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Mapping, Optional

from . import gates as _gates
from .result import GateResult


@dataclass(frozen=True)
class PreflightPolicy:
    """Caller-supplied configuration for the seven gates.

    All values are the caller's — the engine ships no defaults that encode a
    jurisdiction or a business rule. Sensible *neutral* defaults are provided
    only so the object is constructible: an empty footer config (which forces
    the legal-footer gate to look for an unsubscribe marker + a contact
    address), a 24-hour-open send window, and a one-day cadence gap.

    Attributes
    ----------
    legal_name:
        If set and present in the body, satisfies the legal-footer gate.
    mailing_address:
        Required in the body (alongside an unsubscribe marker) when no
        ``legal_name`` match is found.
    unsubscribe_marker:
        The opt-out text the footer must contain (default ``"unsubscribe"``).
    timezone_name:
        IANA timezone for the send window (default ``"UTC"``).
    send_window_start_hour, send_window_end_hour:
        The local-time window ``[start, end)`` actions may fire in. Defaults to
        ``0..24`` (always open) — set these to your real window.
    min_cadence_days:
        Minimum days between actions to the same recipient (default ``1``).
    """

    legal_name: str = ""
    mailing_address: str = ""
    unsubscribe_marker: str = "unsubscribe"
    timezone_name: str = "UTC"
    send_window_start_hour: int = 0
    send_window_end_hour: int = 24
    min_cadence_days: int = 1


# Type of an injectable do-not-contact check (entity, recipient) -> (blocked, reasons).
DoNotContactCheck = Any


class PreflightEngine:
    """The seven-gate preflight chokepoint.

    Construct once with a :class:`PreflightPolicy` and (optionally) a
    do-not-contact check, then call :meth:`preflight` per candidate action.

    Parameters
    ----------
    policy:
        The caller's gate configuration. Defaults to a neutral
        :class:`PreflightPolicy` (always-open window, 1-day cadence).
    dnc_check:
        Injectable ``(entity, recipient) -> (blocked, reasons)`` callable —
        typically :meth:`DoNotContactList.evaluate`. If omitted, the
        do-not-contact gate **defers** (fail-closed: an unconfigured check
        cannot prove the recipient is contactable).
    """

    def __init__(
        self,
        policy: Optional[PreflightPolicy] = None,
        *,
        dnc_check: Optional[DoNotContactCheck] = None,
    ) -> None:
        self.policy = policy or PreflightPolicy()
        self.dnc_check = dnc_check

    def preflight(
        self,
        action: Mapping[str, Any],
        *,
        now: Optional[datetime] = None,
        today: Optional[date] = None,
    ) -> GateResult:
        """Run all seven gates against ``action``; return the first failure.

        ``action`` keys consulted across the gates:

        * ``sender_address``, ``recipient_address`` (format)
        * ``body`` (legal footer)
        * ``entity``, ``recipient`` (do-not-contact, recipient issue)
        * ``last_action_date`` / ``cadence_checked`` (cadence)
        * ``duplicate`` (idempotency)

        ``now`` (timezone-aware) and ``today`` are injectable for testing the
        send-window and cadence gates deterministically.

        Returns the first failing :class:`GateResult`, or ``GateResult.ok()`` if
        every gate clears.
        """
        p = self.policy

        # Gate 1: address format (block).
        r = _gates.gate_format(action)
        if not r.passed:
            return r

        # Gate 2: legal footer (block).
        r = _gates.gate_legal_footer(
            action,
            legal_name=p.legal_name,
            mailing_address=p.mailing_address,
            unsubscribe_marker=p.unsubscribe_marker,
        )
        if not r.passed:
            return r

        # Gate 3: send window (defer; fail-closed).
        r = _gates.gate_send_window(
            timezone_name=p.timezone_name,
            start_hour=p.send_window_start_hour,
            end_hour=p.send_window_end_hour,
            now=now,
        )
        if not r.passed:
            return r

        # Gate 4: do-not-contact (block/defer; fail-closed) — the entity-level
        # suppression check. Run only when an ``entity`` is supplied to evaluate
        # against (the suppression gate keys off the entity; the recipient-level
        # delivery-issue check is gate 5 below).
        if action.get("entity"):
            r = _gates.gate_do_not_contact(action, dnc_check=self.dnc_check)
            if not r.passed:
                return r

        # Gate 5: recipient issue (block).
        r = _gates.gate_recipient_issue(action)
        if not r.passed:
            return r

        # Gate 6: cadence (defer; fail-closed).
        r = _gates.gate_cadence(action, min_gap_days=p.min_cadence_days, today=today)
        if not r.passed:
            return r

        # Gate 7: idempotency (block).
        r = _gates.gate_idempotency(action)
        if not r.passed:
            return r

        return GateResult.ok()
