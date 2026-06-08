"""safe-transactional-mailer — a default-safe transactional message dispatcher.

A small, dependency-free primitive that makes a real (production) send an
explicit, unambiguous opt-in and makes accidental delivery structurally
impossible:

    from safe_transactional_mailer import SafeTransactionalMailer, MailerConfig

    mailer = SafeTransactionalMailer()            # default: TEST MODE, dry-run
    msg_id = mailer.send_message(
        sender_email="from@example.com", sender_name="Sender",
        to_email="real.person@company.example", to_name="Real Person",
        subject="Hello", html_content="<p>Hi</p>",
    )
    # In test mode the recipient is redirected to the configured test address
    # with a "[TEST -> real.person@company.example] Hello" subject; nothing is
    # actually sent (the default transport records the payload).

Public API:

    SafeTransactionalMailer  — the mailer (format gate + test-mode redirect + UTM)
    MailerConfig             — caller-supplied test-mode/allow-list/UTM config
    RecordingTransport       — default dry-run transport (records, no I/O)
    HttpTransport            — optional requests-backed transport (separate adapter)
    is_valid_address         — the RFC-5322-ish format gate
    apply_utm_to_html / build_utm_params / slugify — UTM helpers

Domain-neutral: there is no provider, vertical, or organization vocabulary. The
test recipient(s), allow-list, UTM source/medium, and footer-domain marker are
all caller-supplied. The package imports on bare Python 3.9 with no third-party
dependencies; the HTTP transport's ``requests`` import is deferred until it is
constructed. See ``docs/API.md`` and ``examples/minimal``.
"""
from __future__ import annotations

from .config import MailerConfig
from .mailer import SafeTransactionalMailer
from .transport import HttpTransport, RecordingTransport
from .utm import apply_utm_to_html, build_utm_params, slugify
from .validation import is_valid_address

__all__ = [
    "SafeTransactionalMailer",
    "MailerConfig",
    "RecordingTransport",
    "HttpTransport",
    "is_valid_address",
    "apply_utm_to_html",
    "build_utm_params",
    "slugify",
]

__version__ = "1.0.0"
