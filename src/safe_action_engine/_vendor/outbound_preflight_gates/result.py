"""The structured outcome of a preflight gate.

Every gate returns the same small, inspectable shape: did it pass, which gate
produced the verdict, why, and — for a failure — whether the failure is a hard
*block* (a rule was violated and the action must not fire) or a *defer* (the
gate could not prove the action is safe right now, but a later attempt might
clear). The block/defer split matters operationally: a block usually means
"fix the message" while a defer means "try again later".

The type is frozen so a verdict cannot be mutated after it is emitted — an
audit trail of gate decisions can be trusted not to have been edited in place.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

#: A failure whose remedy is to *change the action* (malformed recipient,
#: missing legal footer, a recipient who has opted out, a duplicate). Hard.
DISPOSITION_BLOCK = "block"

#: A failure whose remedy is to *wait and retry* (outside the send window, a
#: cadence gap not yet elapsed, the do-not-contact check was unavailable). The
#: same action may pass on a later attempt.
DISPOSITION_DEFER = "defer"

#: A passing verdict carries no disposition.
DISPOSITION_PASS = "pass"


@dataclass(frozen=True)
class GateResult:
    """The verdict of a single gate (or of the whole engine).

    Attributes
    ----------
    passed:
        ``True`` if the gate cleared. When ``False``, ``gate`` and ``reason``
        explain which gate failed and why.
    gate:
        The name of the gate that produced the verdict (``None`` on a pass from
        a single gate; the engine reports the *first* failing gate's name).
    reason:
        A short human-readable explanation of a failure (``None`` on a pass).
    disposition:
        One of :data:`DISPOSITION_PASS`, :data:`DISPOSITION_BLOCK`,
        :data:`DISPOSITION_DEFER`. Lets callers route blocks (fix the action)
        and defers (retry later) differently without re-parsing ``reason``.
    """

    passed: bool
    gate: Optional[str] = None
    reason: Optional[str] = None
    disposition: str = DISPOSITION_PASS

    @classmethod
    def ok(cls, gate: Optional[str] = None) -> "GateResult":
        """A passing verdict."""
        return cls(passed=True, gate=gate, reason=None, disposition=DISPOSITION_PASS)

    @classmethod
    def block(cls, gate: str, reason: str) -> "GateResult":
        """A hard block — the action violated a rule and must not fire."""
        return cls(passed=False, gate=gate, reason=reason, disposition=DISPOSITION_BLOCK)

    @classmethod
    def defer(cls, gate: str, reason: str) -> "GateResult":
        """A defer — the gate could not prove safety now; retry may clear it."""
        return cls(passed=False, gate=gate, reason=reason, disposition=DISPOSITION_DEFER)

    def to_dict(self) -> dict:
        """Plain-dict form (e.g. for JSON audit logs)."""
        return {
            "passed": self.passed,
            "gate": self.gate,
            "reason": self.reason,
            "disposition": self.disposition,
        }
