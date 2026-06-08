"""The injectable transport seam — where (and whether) a payload leaves the box.

:class:`SafeTransactionalMailer` performs no network I/O itself. It builds a
fully-resolved send *payload* (after the test-mode redirect and the format gate
have run) and hands it to a *transport*: any object exposing
``send(payload) -> Optional[str]``, returning a message id or ``None``.

Two transports ship here:

- :class:`RecordingTransport` — the **default**. It performs no I/O at all: it
  appends every payload to its :attr:`RecordingTransport.records` list and
  returns a synthetic ``"dry-run-N"`` id. This makes the whole mailer
  exercisable offline, and makes the redirect/validation logic provable without
  ever risking a real send.
- :class:`HttpTransport` — an **optional**, clearly-separated adapter that posts
  the payload to an HTTP endpoint via the third-party ``requests`` library. It
  is constructed lazily (``requests`` is imported inside ``__init__``), so the
  package imports on bare Python 3.9 with no third-party dependencies. Mapping
  the neutral payload onto a specific provider's request schema is a subclass
  hook (:meth:`HttpTransport._to_request`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class RecordingTransport:
    """A dry-run transport that records payloads instead of sending them.

    Performs zero I/O. Every payload handed to :meth:`send` is appended to
    :attr:`records`; the returned message id is a deterministic
    ``"dry-run-<n>"`` string. This is the default transport so that an
    unconfigured mailer is incapable of contacting the network — the safest
    possible default.
    """

    def __init__(self, *, id_prefix: str = "dry-run") -> None:
        self.records: List[Dict[str, Any]] = []
        self._id_prefix = id_prefix

    def send(self, payload: Dict[str, Any]) -> Optional[str]:
        """Record ``payload`` and return a synthetic message id."""
        self.records.append(dict(payload))
        return f"{self._id_prefix}-{len(self.records)}"

    @property
    def last(self) -> Optional[Dict[str, Any]]:
        """The most recently recorded payload, or ``None``."""
        return self.records[-1] if self.records else None


class HttpTransport:
    """An optional ``requests``-backed transport (separate adapter).

    Posts the resolved payload to ``endpoint`` with the given headers. The
    third-party ``requests`` dependency is imported inside ``__init__`` so the
    rest of the package stays import-clean on bare Python 3.9.

    Subclass and override :meth:`_to_request` + :meth:`_extract_message_id` to
    map the neutral payload onto a particular provider's request/response
    schema. The base implementation posts the payload as JSON and reads
    ``messageId`` from the response.
    """

    def __init__(
        self,
        endpoint: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 30.0,
        session: Any = None,
    ) -> None:
        try:
            import requests  # noqa: F401  (optional dependency — imported here on purpose)
        except ImportError as exc:  # pragma: no cover - exercised only without requests
            raise ImportError(
                "HttpTransport requires the optional 'requests' dependency; "
                "install it with `pip install safe-transactional-mailer[http]`, "
                "or use the default RecordingTransport for dry-run/offline use."
            ) from exc
        import requests

        self.endpoint = endpoint
        self.headers = dict(headers or {})
        self.timeout = timeout
        self._session = session or requests.Session()

    def _to_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Map the neutral payload onto request kwargs. Override per provider."""
        return {"json": payload}

    def _extract_message_id(self, response: Any) -> Optional[str]:
        """Read a message id out of the HTTP response. Override per provider."""
        try:
            body = response.json() if response.text else {}
        except ValueError:
            return None
        return body.get("messageId")

    def send(self, payload: Dict[str, Any]) -> Optional[str]:
        """POST the payload and return the provider's message id (or ``None``)."""
        request_kwargs = self._to_request(payload)
        response = self._session.post(
            self.endpoint,
            headers=self.headers or None,
            timeout=self.timeout,
            **request_kwargs,
        )
        if response.status_code >= 400:
            response.raise_for_status()
        return self._extract_message_id(response)
