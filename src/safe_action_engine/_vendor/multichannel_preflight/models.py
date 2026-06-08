"""Value objects shared by the preflight gates — pure standard library.

The only stateful input a gate reads is the per-recipient, per-channel cadence
record: when the last outbound dispatch went out. :class:`ChannelCadenceState`
is that record, kept deliberately minimal and domain-neutral so a caller can
back it with any store (an in-memory dict, a row in their own database, a
cache entry) without this package taking a dependency on it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple

#: Channel identifiers the gates understand. Generic comms-channel names — not
#: a business domain. ``social_dm`` covers any direct-message platform.
VALID_CHANNELS: Tuple[str, ...] = ("linkedin", "whatsapp", "sms", "social_dm")


class InvalidChannelConfig(ValueError):
    """Raised when a :class:`ChannelCadenceState` is built with an unknown
    channel or a non-positive send count."""


@dataclass
class ChannelCadenceState:
    """Per-recipient, per-channel cadence tracker.

    Backs the cadence-sensitive gates (LinkedIn's day-gap; the social-DM
    daily counter is supplied separately as a count). One logical record per
    ``(recipient_id, channel)`` pair. The gates read only
    ``last_dispatched_at``; the other fields are carried for the caller's own
    bookkeeping.

    ``state_id`` / ``last_provider_id`` are opaque caller-supplied identifiers
    (this package never interprets them).
    """

    state_id: str
    recipient_id: str
    channel: str
    last_dispatched_at: datetime
    last_provider_id: Optional[str] = None
    consecutive_send_count: int = 1

    def __post_init__(self) -> None:
        if self.channel not in VALID_CHANNELS:
            raise InvalidChannelConfig(
                f"channel must be one of {VALID_CHANNELS}; got {self.channel!r}"
            )
        if self.consecutive_send_count < 1:
            raise InvalidChannelConfig(
                "consecutive_send_count must be >= 1; got "
                f"{self.consecutive_send_count}"
            )
