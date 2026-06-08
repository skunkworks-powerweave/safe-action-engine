"""Provider abstraction for the bring-your-own-integration pattern.

A :class:`Provider` is the narrow contract every integration must satisfy: turn a
:class:`~byoi_provider_kit.models.Message` into a
:class:`~byoi_provider_kit.models.Result`. There are three concrete shapes here:

* :class:`NullProvider` — the **default-safe** stand-in. It never performs any
  network IO. Instead it returns a typed *blocked* :class:`Result`
  (``status="blocked"``, ``reason_code=TEST_MODE_BLOCKED``) so a suppressed send
  is an auditable record, never a silent drop and never an exception. The
  registry returns this in test mode (the default) before it ever touches the
  registry of real providers.
* :class:`Provider` — the abstract base your concrete adapters subclass.
* :class:`TransportProvider` — a ready-made adapter that puts the only network
  IO in the kit behind an **injectable transport seam**. With the default
  transport (``None``) it does not send anything — it *records* the intended send
  as a ``queued`` dry-run :class:`Result`. Supply a transport callable (e.g. one
  backed by ``requests`` or ``httpx``) to actually dispatch. The kit's
  ``__init__`` imports with zero third-party dependencies because the seam is a
  plain callable, not an SDK import.

This module is pure stdlib; it imports on bare Python 3.9.
"""
from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, Optional

from .models import (
    TEST_MODE_BLOCKED_CODE,
    Message,
    Result,
)

#: Name of the env var the default-safe gate reads. Re-exported here so the
#: blocked-event explanation can reference it without importing the registry.
TEST_MODE_ENV_VAR = "PROVIDER_TEST_MODE"


# ── Provider error hierarchy ──────────────────────────────────────


class ProviderError(Exception):
    """Base for all provider-side errors raised by concrete adapters."""


class ProviderUnavailable(ProviderError):
    """Provider is unreachable (network down, credential invalidated, outage)."""


class ProviderRateLimited(ProviderError):
    """Provider signalled a rate limit (HTTP 429 or equivalent)."""


# ── The abstract contract ─────────────────────────────────────────


class Provider(ABC):
    """Abstract base every integration adapter implements.

    Concrete adapters set :attr:`provider_id` (a stable string key the registry
    indexes by) and :attr:`channel` (one of the generic channel names), and
    implement :meth:`send` and :meth:`health_check`. The kit's gate wraps these
    calls; an adapter is responsible only for its own transport.
    """

    #: Stable identifier the registry indexes this provider by.
    provider_id: str = ""
    #: Generic channel this provider serves (e.g. ``"email"``, ``"sms"``).
    channel: str = ""

    @abstractmethod
    def send(self, message: Message) -> Result:
        """Attempt to deliver ``message``; return a typed :class:`Result`."""

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Return adapter health/diagnostics; called by the host on a schedule."""


# ── The default-safe null provider ────────────────────────────────


class NullProvider(Provider):
    """Default-safe stand-in returned in test mode — never dispatches.

    Returns a :class:`Result` with ``status="blocked"`` and
    ``reason_code=TEST_MODE_BLOCKED`` so the caller can see the suppressed
    attempt in audit logs. This is the cornerstone invariant of the kit: a
    blocked send is a *typed, recorded outcome*, never a silent drop and never a
    raised exception.
    """

    provider_id = "null"

    def __init__(self, channel: str, env_value: Optional[str] = None) -> None:
        self.channel = channel
        #: The observed env value at resolve time, captured for the audit reason.
        self._env_value = env_value

    def _blocked_result(self, message: Optional[Message] = None) -> Result:
        recipient = message.recipient if message is not None else ""
        metadata = dict(message.metadata) if message is not None else {}
        observed = self._env_value if self._env_value is not None else "(unset)"
        return Result(
            channel=self.channel,
            provider_id="null",
            recipient=recipient,
            status="blocked",
            reason_code=TEST_MODE_BLOCKED_CODE,
            reason=(
                "Send suppressed by the default-safe test-mode gate. Set "
                f"{TEST_MODE_ENV_VAR}='false' (literal lowercase) to enable "
                f"real dispatch. Observed {TEST_MODE_ENV_VAR}={observed!r}."
            ),
            metadata=metadata,
        )

    def send(self, message: Message) -> Result:
        return self._blocked_result(message)

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider_id": "null",
            "available": False,
            "reason": (
                "default-safe test mode active (set "
                f"{TEST_MODE_ENV_VAR}=false to enable real dispatch)"
            ),
        }


# ── An unbranded, transport-injectable adapter ────────────────────

#: A transport seam: given the channel, the message, and the adapter's config,
#: perform the actual network send and return ``(provider_message_id, raw)``.
#: Default is ``None`` — see :class:`TransportProvider` for the dry-run behavior.
Transport = Callable[[str, Message, Dict[str, Any]], "TransportSendOutcome"]


class TransportSendOutcome:
    """What an injected transport returns: an id plus an opaque raw response.

    Kept as a tiny typed holder (rather than a bare tuple) so a transport can
    grow fields without breaking callers. ``provider_message_id`` is the id the
    underlying service assigned; ``raw`` is whatever the transport wants to stash
    for diagnostics (a status code, a response body, etc.).
    """

    def __init__(self, provider_message_id: str, raw: Optional[Any] = None) -> None:
        self.provider_message_id = provider_message_id
        self.raw = raw


class TransportProvider(Provider):
    """A concrete adapter whose network IO is behind an injectable seam.

    This is the *only* place in the kit that could touch the network, and it does
    so exclusively through the ``transport`` callable you inject:

    * ``transport=None`` (default) — **dry-run / record mode**. No IO at all; the
      intended send is returned as a ``queued`` :class:`Result` carrying a
      synthesized id and ``reason_code="DRY_RUN_NO_TRANSPORT"``. This is what
      makes the adapter importable and exercisable with zero third-party deps.
    * ``transport=<callable>`` — real dispatch. The callable receives
      ``(channel, message, config)`` and returns a :class:`TransportSendOutcome`.
      A transport backed by ``requests``/``httpx`` is a thin wrapper you supply;
      see ``docs/FORKING.md`` for a worked example that imports the HTTP client
      lazily via ``try/except`` so the kit stays dependency-free by default.

    A :class:`ProviderUnavailable` or :class:`ProviderRateLimited` raised by the
    transport is caught and turned into a typed ``failed`` :class:`Result`, so
    the adapter's contract (always return a :class:`Result`) holds even on error.
    """

    def __init__(
        self,
        provider_id: str,
        channel: str,
        transport: Optional[Transport] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.provider_id = provider_id
        self.channel = channel
        self._transport = transport
        self._config: Dict[str, Any] = dict(config or {})

    def send(self, message: Message) -> Result:
        if self._transport is None:
            # Dry-run: record the intended send without any network IO.
            return Result(
                channel=self.channel,
                provider_id=self.provider_id,
                recipient=message.recipient,
                status="queued",
                provider_message_id=f"dryrun-{uuid.uuid4()}",
                reason_code="DRY_RUN_NO_TRANSPORT",
                reason=(
                    "No transport injected; recorded the intended send as a "
                    "dry-run. Inject a transport callable to dispatch for real."
                ),
                metadata=dict(message.metadata),
            )
        try:
            outcome = self._transport(self.channel, message, self._config)
        except ProviderRateLimited as exc:
            return Result(
                channel=self.channel,
                provider_id=self.provider_id,
                recipient=message.recipient,
                status="failed",
                provider_error_code="RATE_LIMITED",
                reason=str(exc),
                metadata=dict(message.metadata),
            )
        except ProviderUnavailable as exc:
            return Result(
                channel=self.channel,
                provider_id=self.provider_id,
                recipient=message.recipient,
                status="failed",
                provider_error_code="UNAVAILABLE",
                reason=str(exc),
                metadata=dict(message.metadata),
            )
        return Result(
            channel=self.channel,
            provider_id=self.provider_id,
            recipient=message.recipient,
            status="sent",
            provider_message_id=outcome.provider_message_id,
            metadata=dict(message.metadata),
        )

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "channel": self.channel,
            "available": self._transport is not None,
            "reason": (
                "transport injected"
                if self._transport is not None
                else "no transport injected (dry-run mode)"
            ),
        }
