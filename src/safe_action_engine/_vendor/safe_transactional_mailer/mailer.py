"""SafeTransactionalMailer — a test-mode-safe outbound message dispatcher.

The mailer enforces three things, in order, before anything leaves the box:

1. **Format gate** — the recipient and sender addresses must pass the
   RFC-5322-ish :func:`~safe_transactional_mailer.validation.is_valid_address`
   check; a malformed address is refused (returns ``None``), it is never sent.
2. **Test-mode redirect** — in test mode (the default), any recipient not on
   the configured allow-list is **redirected** to the configured test recipient
   with a ``[TEST -> original]`` subject prefix, *before* the payload is built.
   Production sending is reachable only via an explicit, unambiguous opt-in
   (``MailerConfig.from_env`` flips to production only on the literal
   ``"false"``).
3. **UTM injection** — when enabled and UTM params are supplied, the links in
   the HTML body are stamped with attribution parameters.

The resolved payload is then handed to an **injectable transport**
(:class:`~safe_transactional_mailer.transport.RecordingTransport` by default,
which records the payload and performs no I/O). No network code lives in this
module. Steps 1 and 2 — the redirect and the gate — are preserved byte-for-byte
from the production mailer this was extracted from.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .config import MailerConfig
from .transport import RecordingTransport
from .utm import apply_utm_to_html
from .validation import is_valid_address

logger = logging.getLogger("safe_transactional_mailer")


class SafeTransactionalMailer:
    """A transactional mailer that is default-safe and transport-agnostic.

    Parameters
    ----------
    config:
        The :class:`MailerConfig` carrying the test-mode flag, allow-list,
        redirect target, and UTM defaults. Defaults to a fresh ``MailerConfig()``
        — which is in **test mode**.
    transport:
        Any object exposing ``send(payload) -> Optional[str]``. Defaults to a
        :class:`RecordingTransport` (dry-run; records payloads, no I/O). Inject
        an :class:`~safe_transactional_mailer.transport.HttpTransport` (or your
        own) to actually deliver.
    """

    def __init__(
        self,
        config: Optional[MailerConfig] = None,
        transport: Optional[Any] = None,
    ) -> None:
        self.config = config or MailerConfig()
        self.transport = transport if transport is not None else RecordingTransport()

    def send_message(
        self,
        sender_email: str,
        sender_name: str,
        to_email: str,
        to_name: str,
        subject: str,
        html_content: str,
        text_content: str = "",
        tags: Optional[List[str]] = None,
        params: Optional[Dict[str, str]] = None,
        reply_to_email: Optional[str] = None,
        utm_params: Optional[Dict[str, str]] = None,
        attachment: Optional[List[Dict[str, str]]] = None,
        scheduled_at: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        template_id: Optional[int] = None,
    ) -> Optional[str]:
        """Resolve and dispatch one outbound message. Returns a message id or ``None``.

        Returns ``None`` (without contacting the transport) if either address
        fails the format gate. In test mode, a non-allowlisted recipient is
        redirected to the configured test recipient with a ``[TEST -> original]``
        subject prefix before the payload is built and handed to the transport.
        """
        if not is_valid_address(to_email):
            logger.error("INVALID RECIPIENT BLOCKED: '%s'", to_email)
            return None
        if not is_valid_address(sender_email):
            logger.error("INVALID SENDER BLOCKED: '%s'", sender_email)
            return None

        # Test-mode allow-list + redirect-with-prefix. PRESERVED byte-for-byte:
        # any recipient not on the allow-list is redirected to the configured
        # test recipient BEFORE any send is attempted.
        if self.config.test_mode:
            test_allowlist = self.config.effective_allowlist()
            if to_email.lower().strip() not in test_allowlist:
                original_to = to_email
                to_email = self.config.redirect_target()
                to_name = f"[TEST] {to_name}"
                subject = f"[TEST -> {original_to}] {subject}"
                logger.info("TEST MODE: redirecting %s -> %s", original_to, to_email)

        # UTM injection (no-op when a template id is set).
        if self.config.utm_tracking_enabled and utm_params and not template_id:
            html_content = apply_utm_to_html(
                html_content, utm_params, footer_domain=self.config.footer_domain
            )

        payload: Dict[str, Any] = {
            "sender": {"email": sender_email, "name": sender_name},
            "to": [{"email": to_email, "name": to_name}],
        }
        if template_id:
            payload["templateId"] = int(template_id)
            if subject:
                payload["subject"] = subject
            if text_content:
                payload["textContent"] = text_content
        else:
            payload["subject"] = subject
            payload["htmlContent"] = html_content
            if text_content:
                payload["textContent"] = text_content
        if tags:
            payload["tags"] = tags
        if params:
            payload["params"] = params
        if reply_to_email:
            payload["replyTo"] = {"email": reply_to_email}
        if attachment:
            payload["attachment"] = attachment
        if scheduled_at:
            payload["scheduledAt"] = scheduled_at
        if headers:
            payload["headers"] = headers

        try:
            message_id = self.transport.send(payload)
            if message_id:
                logger.info(
                    "Message dispatched: %s -> %s (id: %s)",
                    sender_email, to_email, message_id,
                )
            return message_id
        except Exception as exc:  # noqa: BLE001 - mirror source: never raise into caller
            logger.error("Failed to dispatch message to %s: %s", to_email, exc)
            return None
