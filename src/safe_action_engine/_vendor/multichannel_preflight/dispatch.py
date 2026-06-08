"""Preflight-gated outbound dispatcher with an injectable transport seam.

:class:`OutboundDispatcher` ties the per-channel gates in :mod:`.gates` to the
act of actually sending. The contract is simple and fail-closed:

1. Run the channel's preflight gate.
2. If it does **not** pass, return a deferred :class:`DispatchOutcome` and call
   no transport — nothing leaves the building.
3. If it passes, hand the action to the injected ``transport``.

The ``transport`` is the only place any network I/O lives, and it is an
**injectable seam that defaults to ``None``**. With no transport, the
dispatcher runs in **dry-run / record mode**: a passing gate produces a
``sent=False`` outcome whose ``transport_result`` records what *would* have
been sent. That makes the whole flow exercisable offline with zero
third-party dependencies — the gate logic, the fail-closed behaviour, and the
recording path are all pure standard library.

To actually send, pass any object (or callable) implementing the
:class:`Transport` shape::

    def send(action: OutboundAction) -> object: ...

An unbranded :class:`RequestsTransport` adapter (which posts to a webhook URL
using the optional ``requests`` dependency) is provided as an example; it is
imported lazily so importing this package never requires ``requests``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Union

from .gates import (
    PreflightResult,
    preflight_linkedin,
    preflight_sms,
    preflight_social_dm,
    preflight_whatsapp,
)
from .models import VALID_CHANNELS, ChannelCadenceState


@dataclass(frozen=True)
class OutboundAction:
    """A single outbound action a caller wants to dispatch.

    Domain-neutral: a ``message`` body addressed to a ``recipient_id`` on a
    ``channel``. ``metadata`` carries whatever the caller's transport needs
    (e.g. a subject, a template id, provider routing hints).
    """

    channel: str
    recipient_id: str
    message: str
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DispatchOutcome:
    """Result of an :meth:`OutboundDispatcher.dispatch` call.

    Frozen so it cannot be mutated after emission (no audit-trail tampering).

    - ``sent`` — ``True`` only when a real transport accepted the action.
    - ``preflight`` — the gate result (``preflight.passed`` tells you whether
      the action cleared compliance).
    - ``transport_result`` — what the transport returned, or, in dry-run mode,
      the recorded ``{"dry_run": True, ...}`` payload of what would have been
      sent. ``None`` when the gate deferred (nothing was attempted).
    """

    action: OutboundAction
    preflight: PreflightResult
    sent: bool
    transport_result: Optional[Any] = None

    @property
    def deferred(self) -> bool:
        """True when the preflight gate blocked the action."""
        return not self.preflight.passed


# A transport is either an object with a ``send(action) -> result`` method or a
# plain ``callable(action) -> result``. ``None`` selects dry-run/record mode.
Transport = Union[Callable[[OutboundAction], Any], Any]


class OutboundDispatcher:
    """Run the per-channel preflight gate, then dispatch via an injected seam.

    Parameters
    ----------
    transport:
        Injectable transport seam. ``None`` (the default) selects dry-run mode
        — a passing gate records what *would* be sent and returns
        ``sent=False``. Otherwise an object with a ``send(action)`` method, or
        a callable taking the :class:`OutboundAction`.
    """

    def __init__(self, transport: Optional[Transport] = None) -> None:
        self._transport = transport

    def preflight(
        self,
        action: OutboundAction,
        *,
        cadence_state: Optional[ChannelCadenceState] = None,
        **rule_kwargs: Any,
    ) -> PreflightResult:
        """Evaluate the gate for ``action.channel`` without dispatching.

        ``rule_kwargs`` are forwarded to the underlying gate, so the
        channel-specific inputs are passed through verbatim:

        - linkedin: ``provider_capability_flags``, ``now``, ``cadence_days``
        - whatsapp: ``last_inbound_at``, ``is_template_message``,
          ``template_id``, ``now``, ``window_hours``
        - sms: ``recipient_timezone`` (required), ``recipient_local_now``,
          ``utc_now``, ``quiet_hours_start``, ``quiet_hours_end``
        - social_dm: ``platform`` (required), ``daily_dispatch_count``
          (required), ``daily_limits``, ``default_daily_limit``
        """
        channel = action.channel
        if channel not in VALID_CHANNELS:
            raise ValueError(
                f"channel must be one of {VALID_CHANNELS}; got {channel!r}"
            )
        rid = action.recipient_id
        if channel == "linkedin":
            return preflight_linkedin(rid, cadence_state, **rule_kwargs)
        if channel == "whatsapp":
            return preflight_whatsapp(rid, cadence_state, **rule_kwargs)
        if channel == "sms":
            return preflight_sms(rid, **rule_kwargs)
        # social_dm
        return preflight_social_dm(rid, cadence_state, **rule_kwargs)

    def dispatch(
        self,
        action: OutboundAction,
        *,
        cadence_state: Optional[ChannelCadenceState] = None,
        **rule_kwargs: Any,
    ) -> DispatchOutcome:
        """Gate, then dispatch ``action`` — fail-closed.

        If the gate does not pass, nothing is sent: a deferred
        :class:`DispatchOutcome` is returned with ``transport_result=None``.
        If it passes and no transport is wired, the action is *recorded*
        (dry-run, ``sent=False``). With a transport, the action is sent and
        ``sent=True``.
        """
        result = self.preflight(action, cadence_state=cadence_state, **rule_kwargs)
        if not result.passed:
            return DispatchOutcome(action=action, preflight=result, sent=False)

        if self._transport is None:
            recorded = {
                "dry_run": True,
                "channel": action.channel,
                "recipient_id": action.recipient_id,
                "message": action.message,
                "metadata": dict(action.metadata),
            }
            return DispatchOutcome(
                action=action, preflight=result, sent=False, transport_result=recorded
            )

        send = getattr(self._transport, "send", None)
        transport_result = send(action) if callable(send) else self._transport(action)
        return DispatchOutcome(
            action=action, preflight=result, sent=True, transport_result=transport_result
        )


class RequestsTransport:
    """Example transport adapter that POSTs an action to a webhook URL.

    Unbranded and provider-agnostic: it serialises the :class:`OutboundAction`
    to JSON and posts it to ``url``. Substitute your own transport for a real
    provider SDK — anything with a ``send(action)`` method (or a bare callable)
    satisfies the seam.

    The ``requests`` dependency is imported lazily inside ``__init__`` so that
    importing :mod:`multichannel_preflight` never requires it. Install it with
    the ``http`` extra: ``pip install multichannel-preflight[http]``.
    """

    def __init__(self, url: str, *, timeout: float = 10.0) -> None:
        try:  # lazy, optional dependency — never required to import the package
            import requests  # type: ignore
        except ImportError as exc:  # pragma: no cover - exercised via importorskip
            raise ImportError(
                "RequestsTransport needs the 'requests' package. Install it with "
                "`pip install multichannel-preflight[http]`, or supply your own "
                "transport (any object with a send(action) method)."
            ) from exc
        self._requests = requests
        self._url = url
        self._timeout = timeout

    def send(self, action: OutboundAction) -> Mapping[str, Any]:
        resp = self._requests.post(
            self._url,
            json={
                "channel": action.channel,
                "recipient_id": action.recipient_id,
                "message": action.message,
                "metadata": dict(action.metadata),
            },
            timeout=self._timeout,
        )
        return {"status_code": resp.status_code, "url": self._url}
