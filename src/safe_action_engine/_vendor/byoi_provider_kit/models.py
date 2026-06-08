"""Generic transport records for the bring-your-own-integration pattern.

Two plain dataclasses carry everything the kit needs and nothing domain-specific:

* :class:`Message` — the thing to send: a recipient address, a body, and a free
  ``metadata`` bag. The channel-specific addressing convention (a URL, an E.164
  phone number, a handle) lives in ``recipient`` / ``metadata``, so this stays a
  neutral envelope rather than a channel-aware union.
* :class:`Result` — the typed outcome of an attempt. Crucially, a blocked or
  suppressed attempt is *also* a :class:`Result` (``status="blocked"``) carrying
  a machine-readable ``reason_code`` and a human ``reason`` — never a silent drop
  and never a raised exception. That auditable-suppression invariant is the whole
  point of the test-mode gate downstream.

Both are pure stdlib and import on bare Python 3.9 with no third-party deps.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

#: Generic communication channels. These are channel *names*, not vendors and not
#: a business domain — an integration can be registered under any of them, and a
#: caller may add its own by registering providers under a new key.
VALID_CHANNELS: Tuple[str, ...] = (
    "email",
    "linkedin",
    "whatsapp",
    "sms",
    "social",
)

#: Result statuses. ``blocked`` is the load-bearing one: it is how a suppressed
#: attempt is surfaced as a first-class, auditable outcome.
VALID_RESULT_STATUSES: Tuple[str, ...] = (
    "sent",
    "queued",
    "failed",
    "blocked",
)

#: The reason code stamped on a result that the default-safe test-mode gate
#: suppressed. Callers can branch on this to distinguish "we deliberately did not
#: send because the kit is in test mode" from a real transport failure.
TEST_MODE_BLOCKED_CODE: str = "TEST_MODE_BLOCKED"


@dataclass
class Message:
    """A single outbound message handed to a provider.

    ``recipient`` holds whatever addressing string the target channel expects
    (an address, a phone number in E.164, a profile URL, a handle). The kit does
    not interpret it; the concrete adapter does. ``metadata`` is an open bag for
    correlation ids, tenant ids, or any caller-supplied context.
    """

    recipient: str
    body: str
    subject: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Result:
    """The typed outcome of a send attempt — including a suppressed one.

    A :class:`NullProvider` (test mode) returns a ``Result`` with
    ``status="blocked"`` and ``reason_code=TEST_MODE_BLOCKED``: the attempt is
    *recorded*, not silently dropped and not raised. Real adapters return
    ``sent`` / ``queued`` / ``failed`` and populate ``provider_message_id`` /
    ``provider_error_code`` as appropriate.
    """

    channel: str
    provider_id: str
    recipient: str
    status: str
    attempted_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    provider_message_id: Optional[str] = None
    provider_error_code: Optional[str] = None
    #: Machine-readable reason a non-``sent`` result occurred (e.g. the
    #: test-mode block code). Stable enough to branch on in calling code.
    reason_code: Optional[str] = None
    #: Human-readable explanation, safe to surface in an audit log or UI.
    reason: str = ""
    #: Open bag mirroring the originating message's metadata, for correlation.
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_blocked(self) -> bool:
        """True if this result represents an auditable suppression, not a send."""
        return self.status == "blocked"

    @property
    def was_suppressed_by_test_mode(self) -> bool:
        """True specifically when the default-safe test-mode gate blocked the send."""
        return self.status == "blocked" and self.reason_code == TEST_MODE_BLOCKED_CODE
