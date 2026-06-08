"""Do-not-contact evaluation — config-driven suppression of recipients.

A recipient (or the entity it belongs to) may be off-limits for outbound for
several independent reasons. This module evaluates them against *caller-supplied*
rules, so it carries no business vocabulary of its own:

  1. **Recipient-level delivery issues** — a recipient flagged as a hard bounce,
     a complaint, an opt-out/unsubscribe, blocked, or invalid is always
     suppressed, regardless of any other rule.
  2. **Status triggers** — the entity's ``status`` matches one of the
     caller's suppression statuses (e.g. an existing relationship you do not
     re-solicit). Caller supplies the set.
  3. **Segment/bucket triggers** — the entity's ``segment`` matches one of the
     caller's suppression segments. Caller supplies the set.
  4. **A boolean suppression flag** — the entity carries an explicit
     ``suppressed`` truthy marker (e.g. an open relationship recorded upstream).

The check returns ``(blocked, reasons)`` — the first delivery-issue reason wins
for the recipient layer, and all matching entity-level reasons accumulate so the
caller can see every rule that fired.

Public API::

    dnc = DoNotContactList(
        suppressed_statuses={"existing_relationship", "former_relationship"},
        suppressed_segments={"do_not_solicit"},
    )
    blocked, reasons = dnc.evaluate(entity={"status": "..."}, recipient={...})

The default ``DELIVERY_ISSUE_EVENT_TYPES`` map (hard-bounce / complaint /
opt-out / blocked / invalid / error) is universal across delivery providers; the
*status* and *segment* trigger sets are entirely caller-defined.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

logger = logging.getLogger("outbound_preflight_gates.do_not_contact")


#: Delivery-event names that mark a recipient as having a hard delivery issue,
#: mapped to a stable normalized reason. Universal across delivery providers —
#: these are industry-standard event names, not a vendor's vocabulary.
DELIVERY_ISSUE_EVENT_TYPES: Dict[str, str] = {
    "hardBounce": "hard_bounce",
    "hard_bounce": "hard_bounce",
    "complaint": "complaint",
    "complained": "complaint",
    "unsubscribed": "unsubscribed",
    "opt_out": "unsubscribed",
    "blocked": "blocked",
    "invalid": "invalid",
    "error": "error",
}


def _norm_set(values: Optional[Iterable[str]]) -> frozenset:
    """Lower-cased, stripped, non-empty members of ``values`` (or empty)."""
    if not values:
        return frozenset()
    return frozenset(
        v.strip().lower() for v in values if isinstance(v, str) and v.strip()
    )


def evaluate_recipient_issue(
    recipient: Mapping[str, Any],
) -> Tuple[bool, Optional[str]]:
    """Check a recipient for a hard delivery issue.

    Looks for an explicit ``issue``/``has_issue`` marker (with optional
    ``issue_type``) first, then for inline boolean delivery flags
    (hard bounce / complaint / opt-out / blocked / invalid). Returns
    ``(has_issue, normalized_reason)``; ``(False, None)`` when clean.

    This is the recipient layer of the do-not-contact check and always applies,
    independent of any caller-supplied status/segment rules.
    """
    recipient = recipient or {}

    # An upstream system may have already classified the issue.
    if recipient.get("issue") is True or recipient.get("has_issue") is True:
        return True, recipient.get("issue_type") or "error"

    # Otherwise look for inline boolean delivery flags.
    if recipient.get("hard_bounce") or recipient.get("hardBounce"):
        return True, "hard_bounce"
    if recipient.get("complaint") or recipient.get("complained"):
        return True, "complaint"
    if recipient.get("unsubscribed") or recipient.get("opt_out"):
        return True, "unsubscribed"
    if recipient.get("blocked"):
        return True, "blocked"
    if recipient.get("invalid"):
        return True, "invalid"
    return False, None


def evaluate_delivery_events(
    events: Iterable[Mapping[str, Any]],
) -> Tuple[bool, Optional[str]]:
    """Scan a list of delivery-event records for a hard delivery issue.

    Each event is a mapping with an ``event`` key naming a delivery outcome
    (e.g. ``"hardBounce"``, ``"complaint"``). Returns the first matching
    normalized reason, or ``(False, None)`` if none of the events is an issue.
    """
    for ev in events or []:
        event_type = (ev or {}).get("event", "")
        if event_type in DELIVERY_ISSUE_EVENT_TYPES:
            return True, DELIVERY_ISSUE_EVENT_TYPES[event_type]
    return False, None


class DoNotContactList:
    """Config-driven do-not-contact evaluator — neutral across domains.

    The suppression rules are supplied by the caller at construction; this class
    has no built-in vocabulary. Three entity-level rule sets plus the universal
    recipient-issue check:

    Parameters
    ----------
    suppressed_statuses:
        Entity ``status`` values that suppress (e.g. an existing or former
        relationship you do not re-solicit). Matched case-insensitively.
    suppressed_segments:
        Entity ``segment`` values that suppress. Matched case-insensitively.
    status_field:
        The entity attribute holding its status (default ``"status"``).
    segment_field:
        The entity attribute holding its segment (default ``"segment"``).
    suppressed_flag_field:
        An entity attribute whose truthy value suppresses outright (default
        ``"suppressed"``).
    """

    def __init__(
        self,
        *,
        suppressed_statuses: Optional[Iterable[str]] = None,
        suppressed_segments: Optional[Iterable[str]] = None,
        status_field: str = "status",
        segment_field: str = "segment",
        suppressed_flag_field: str = "suppressed",
    ) -> None:
        self._statuses = _norm_set(suppressed_statuses)
        self._segments = _norm_set(suppressed_segments)
        self._status_field = status_field
        self._segment_field = segment_field
        self._flag_field = suppressed_flag_field

    def evaluate(
        self,
        entity: Optional[Mapping[str, Any]] = None,
        recipient: Optional[Mapping[str, Any]] = None,
    ) -> Tuple[bool, List[str]]:
        """Evaluate an ``(entity, recipient)`` pair against all rules.

        Returns ``(blocked, reasons)``. ``reasons`` accumulates every rule that
        fired (the recipient-issue layer contributes a single
        ``recipient_issue:<type>`` reason; entity rules add their own). When no
        inputs are supplied and no rules match, returns ``(False, [])``.
        """
        entity = entity or {}
        recipient = recipient or {}
        reasons: List[str] = []

        # 1) Recipient-level delivery issue — always applies.
        if recipient:
            has_issue, issue_type = evaluate_recipient_issue(recipient)
            if has_issue:
                reasons.append(f"recipient_issue:{issue_type}")

        # 2) Explicit suppression flag on the entity.
        if entity.get(self._flag_field):
            reasons.append("suppressed_flag")

        # 3) Status trigger.
        status = str(entity.get(self._status_field) or "").strip().lower()
        if status and status in self._statuses:
            reasons.append(f"status:{status}")

        # 4) Segment trigger.
        segment = str(entity.get(self._segment_field) or "").strip().lower()
        if segment and segment in self._segments:
            reasons.append(f"segment:{segment}")

        return (len(reasons) > 0, reasons)
