"""Caller-supplied mailer configuration — the test-mode + UTM contract as data.

Every safety-relevant knob (test mode, the allow-list, the test recipient that
non-allowlisted addresses are redirected to, the UTM source/medium, the footer
domain) is declared here, by the caller, rather than baked in. There is no
provider, vertical, or organization vocabulary in this module.

The single most important field is :attr:`MailerConfig.test_mode`. It is
**default-safe**: a fresh ``MailerConfig()`` is in test mode, and *only* the
literal string ``"false"`` flips it to production via :meth:`from_env`. Any
other value — ``"0"``, ``"no"``, ``"FALSE"``, ``""``, unset — leaves the mailer
in test mode. This mirrors the discipline that a real send must be an explicit,
unambiguous opt-in and can never be reached by accident.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


def _normalize_test_mode(raw: Optional[str]) -> bool:
    """Return the production-enable decision for a raw env value.

    Production (``test_mode=False``) is enabled **only** when the value is the
    exact literal string ``"false"``. Every other value — including ``None``,
    ``""``, ``"0"``, ``"no"``, ``"FALSE"``, and even ``" false"`` with stray
    whitespace — keeps test mode on. The match is intentionally strict (no
    case-folding, no stripping): a real send must be an unambiguous opt-in that
    cannot be reached by a near-miss value.
    """
    return raw != "false"


@dataclass
class MailerConfig:
    """The mailer's safety + tracking configuration.

    Parameters
    ----------
    test_mode:
        When ``True`` (the default), every recipient not on
        :attr:`test_allowlist` is redirected to :attr:`test_recipients`\\ ``[0]``
        with a ``[TEST -> original]`` subject prefix *before* any send is
        attempted. Defaults to ``True`` — production is an explicit opt-in.
    test_recipients:
        The allow-listed test addresses. The first entry is the redirect
        target. Must be non-empty whenever ``test_mode`` is ``True``.
    test_allowlist:
        Addresses that are *not* redirected even in test mode. Defaults to
        ``test_recipients`` if left empty.
    utm_tracking_enabled:
        Whether :class:`SafeTransactionalMailer` injects UTM parameters into
        message links. Defaults to ``True``.
    utm_source / utm_medium:
        The ``utm_source`` / ``utm_medium`` query values stamped on links.
    footer_domain:
        A domain marker used to classify a link as a ``_footer`` link (a link
        whose URL contains this domain). Caller-supplied; empty disables the
        footer classification. No legal/footer text is hard-coded here — that is
        the caller's responsibility (see ``docs/FORKING.md``).
    """

    test_mode: bool = True
    test_recipients: List[str] = field(default_factory=lambda: ["test@example.com"])
    test_allowlist: List[str] = field(default_factory=list)
    utm_tracking_enabled: bool = True
    utm_source: str = "outbound"
    utm_medium: str = "message"
    footer_domain: str = ""

    @classmethod
    def from_env(
        cls,
        *,
        test_mode_var: str = "MAILER_TEST_MODE",
        env: Optional[dict] = None,
        **overrides,
    ) -> "MailerConfig":
        """Build a config, reading the test-mode flag from the environment.

        ``test_mode`` is derived from ``env[test_mode_var]`` via
        :func:`_normalize_test_mode`: production is enabled **only** when that
        value is the literal string ``"false"``. All other ``MailerConfig``
        fields may be passed as keyword ``overrides``.
        """
        source = os.environ if env is None else env
        return cls(test_mode=_normalize_test_mode(source.get(test_mode_var)), **overrides)

    def effective_allowlist(self) -> frozenset:
        """The normalized (lowercased, stripped) set of non-redirected addresses.

        Falls back to :attr:`test_recipients` when :attr:`test_allowlist` is
        empty, so the configured test recipients are always allowed through.
        """
        source = self.test_allowlist or self.test_recipients
        return frozenset(addr.lower().strip() for addr in source)

    def redirect_target(self) -> str:
        """The address non-allowlisted recipients are redirected to in test mode."""
        if not self.test_recipients:
            raise ValueError(
                "test_mode is on but test_recipients is empty; supply at least "
                "one test recipient (the first is the redirect target)"
            )
        return self.test_recipients[0]

    def utm_defaults(self) -> Tuple[str, str]:
        """The ``(utm_source, utm_medium)`` pair stamped on links."""
        return self.utm_source, self.utm_medium
