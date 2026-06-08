"""gdpr-safe-visitor-models — privacy-safe visitor events + consent-gated activation.

Public API:

    from gdpr_safe_visitor_models import (
        AnonymousVisitorEvent, IdentifiedVisitorEvent, VisitorProviderConfig,
        hash_ip,
        InvalidVisitorEvent, JurisdictionAcknowledgementRequired,
        VALID_SCOPES, VALID_UNCERTAINTY,
        VALID_PROVIDER_KINDS, VALID_AUTH_METHODS, VALID_JURISDICTIONS,
    )

Two structural invariants: visitor events store a *hashed* IP and reject a raw
one, and a provider config cannot be activated without an explicit
jurisdiction acknowledgement. Domain-neutral — provider kinds, auth methods,
and acknowledgeable jurisdictions are caller-overridable. See ``docs/API.md``
and ``examples/minimal``.
"""
from __future__ import annotations

from .models import (
    VALID_AUTH_METHODS,
    VALID_JURISDICTIONS,
    VALID_PROVIDER_KINDS,
    VALID_SCOPES,
    VALID_UNCERTAINTY,
    AnonymousVisitorEvent,
    IdentifiedVisitorEvent,
    InvalidVisitorEvent,
    JurisdictionAcknowledgementRequired,
    VisitorProviderConfig,
    hash_ip,
)

__all__ = [
    "AnonymousVisitorEvent",
    "IdentifiedVisitorEvent",
    "VisitorProviderConfig",
    "hash_ip",
    "InvalidVisitorEvent",
    "JurisdictionAcknowledgementRequired",
    "VALID_SCOPES",
    "VALID_UNCERTAINTY",
    "VALID_PROVIDER_KINDS",
    "VALID_AUTH_METHODS",
    "VALID_JURISDICTIONS",
]

__version__ = "1.0.0"
