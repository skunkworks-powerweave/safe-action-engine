"""Privacy-safe web-visitor event models + consent-gated provider activation.

Two structural invariants, both enforced in ``__post_init__`` (no third-party
deps — pure dataclasses + stdlib):

* **Hash-only visitor events.** :class:`AnonymousVisitorEvent` stores only a
  *hashed* IP (``visitor_ip_address_hash``), never a raw address. The field is
  required and must be a non-empty string; a record built without it is
  rejected. Use :func:`hash_ip` to derive the hash from a raw IP at the edge so
  the raw value never enters the model at all.

* **Consent-gated activation.** :class:`VisitorProviderConfig` cannot be flipped
  to ``is_active=True`` unless the operator has *both* set
  ``acknowledged_jurisdiction=True`` *and* supplied a non-empty
  ``jurisdiction_acknowledgement_text`` (the operator's verbatim acknowledgement
  that a privacy regime — GDPR / CCPA / PECR / LGPD / … — applies). Otherwise the
  constructor raises :class:`JurisdictionAcknowledgementRequired`. An *inactive*
  config needs no acknowledgement; the gate guards activation, not the row.

The model is domain-neutral: provider *kinds*, *auth methods*, and the set of
acknowledgeable *jurisdictions* are caller-overridable module-level tuples, and
the only "vendor" provider kind shipped is the unbranded ``"example_pixel"``.

See ``docs/API.md``, ``docs/MOAT.md``, and ``examples/minimal``.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple


# ── Module-level constants ─────────────────────────────────────

#: Generic scope vocabulary for the optional governance tag block. These are
#: deliberately generic ("subject" = the entity an event is about); a fork can
#: substitute its own labels by passing a ``scope`` outside this set is rejected,
#: so override the constant if you need a different vocabulary.
VALID_SCOPES: Tuple[str, ...] = ("subject", "cohort", "tenant")

#: Generic uncertainty band for the optional governance tag block.
VALID_UNCERTAINTY: Tuple[str, ...] = ("low", "medium", "high")

#: Provider *kinds* a visitor-identification config may declare. The only entry
#: shipped is the unbranded ``"example_pixel"`` (a generic first-party pixel) and
#: ``"custom"`` (an escape hatch). A fork supplies its own provider abstractions
#: by overriding this tuple — there is no built-in vendor vocabulary.
VALID_PROVIDER_KINDS: Tuple[str, ...] = ("example_pixel", "custom")

#: Generic authentication methods a provider config may declare.
VALID_AUTH_METHODS: Tuple[str, ...] = ("oauth", "api_key", "pixel_only")

#: The set of privacy regimes the operator can explicitly acknowledge. Seeded
#: with the four most commonly cited; extend it for your jurisdiction (e.g. add
#: ``"PDPA"``). Acknowledging a *named* regime is optional metadata — the
#: substrate gate is the ``acknowledged_jurisdiction`` boolean + the verbatim
#: text — but if a name is supplied it must be in this set so an audit trail
#: never carries an unrecognised label.
VALID_JURISDICTIONS: Tuple[str, ...] = ("GDPR", "CCPA", "PECR", "LGPD")


# ── Helpers ────────────────────────────────────────────────────


def hash_ip(raw_ip: str, *, salt: str = "") -> str:
    """Derive a privacy-safe hash of a raw IP so the raw value never persists.

    Call this at the edge (the ingestion boundary) and store *only* the return
    value on :class:`AnonymousVisitorEvent`. Uses SHA-256 over the UTF-8 bytes of
    ``salt + raw_ip``; supply a per-deployment ``salt`` to defeat rainbow-table
    reversal of the (small) IPv4 space. Pure stdlib — no third-party dependency.

    Raises:
        InvalidVisitorEvent: if ``raw_ip`` is not a non-empty string.
    """
    if not isinstance(raw_ip, str) or not raw_ip.strip():
        raise InvalidVisitorEvent("raw_ip must be a non-empty string")
    return hashlib.sha256((salt + raw_ip).encode("utf-8")).hexdigest()


# ── Exceptions ─────────────────────────────────────────────────


class InvalidVisitorEvent(Exception):
    """Raised when a visitor event or provider config fails validation."""


class JurisdictionAcknowledgementRequired(Exception):
    """The consent-gated activation contract was violated.

    Raised when a :class:`VisitorProviderConfig` is set to ``is_active=True``
    without the operator having acknowledged that a privacy regime applies —
    i.e. ``acknowledged_jurisdiction`` is not ``True`` or
    ``jurisdiction_acknowledgement_text`` is missing/blank. This guards
    *activation* (turning a tracker on), not individual data rows.
    """


# ── Dataclasses ────────────────────────────────────────────────


@dataclass
class VisitorProviderConfig:
    """A visitor-identification provider configuration.

    Consent-gated activation invariant: setting ``is_active=True`` requires both
    ``acknowledged_jurisdiction=True`` AND a non-empty
    ``jurisdiction_acknowledgement_text``. Otherwise construction raises
    :class:`JurisdictionAcknowledgementRequired`. An inactive config (the
    default) needs no acknowledgement.

    ``provider_kind`` and ``auth_method`` are validated against the
    caller-overridable :data:`VALID_PROVIDER_KINDS` / :data:`VALID_AUTH_METHODS`
    tuples. The optional ``acknowledged_jurisdictions`` tuple records *which*
    named regimes the operator confirmed (each must be in
    :data:`VALID_JURISDICTIONS`); the legacy boolean remains the activation gate.
    """

    provider_id: str
    tenant_id: str
    provider_kind: str
    auth_method: str
    pixel_snippet: Optional[str] = None
    is_active: bool = False
    # Consent-gated activation contract
    acknowledged_jurisdiction: bool = False
    jurisdiction_acknowledgement_text: Optional[str] = None
    # Explicit list of privacy regimes the operator has acknowledged. Empty
    # tuple means "no specific regime named"; non-empty means each entry MUST be
    # in ``VALID_JURISDICTIONS``. The boolean ``acknowledged_jurisdiction``
    # remains the activation gate; this tuple carries the WHAT — useful for audit
    # ("operator confirmed GDPR + PECR apply to this tracker").
    acknowledged_jurisdictions: Tuple[str, ...] = ()
    # Optional governance tag block
    scope: str = "tenant"
    signal_type: str = "visitor_id_provider"
    attribution: str = ""
    uncertainty: str = "medium"
    verbatim_response: Optional[str] = None

    def __post_init__(self) -> None:
        if self.provider_kind not in VALID_PROVIDER_KINDS:
            raise InvalidVisitorEvent(
                f"provider_kind must be one of {VALID_PROVIDER_KINDS}; "
                f"got {self.provider_kind!r}"
            )
        if self.auth_method not in VALID_AUTH_METHODS:
            raise InvalidVisitorEvent(
                f"auth_method must be one of {VALID_AUTH_METHODS}; "
                f"got {self.auth_method!r}"
            )
        if self.scope not in VALID_SCOPES:
            raise InvalidVisitorEvent(
                f"scope must be one of {VALID_SCOPES}; got {self.scope!r}"
            )
        if self.uncertainty not in VALID_UNCERTAINTY:
            raise InvalidVisitorEvent(
                f"uncertainty must be one of {VALID_UNCERTAINTY}; "
                f"got {self.uncertainty!r}"
            )
        # Validate the named jurisdictions tuple. Empty is allowed (the boolean
        # ``acknowledged_jurisdiction`` remains the substrate gate); each present
        # entry MUST be in the canonical set so audit logs never carry an
        # unrecognised regime label.
        if self.acknowledged_jurisdictions:
            if not isinstance(self.acknowledged_jurisdictions, tuple):
                # Be helpful — accept lists too but coerce in-place so the
                # dataclass invariant holds.
                if isinstance(self.acknowledged_jurisdictions, list):
                    object.__setattr__(
                        self,
                        "acknowledged_jurisdictions",
                        tuple(self.acknowledged_jurisdictions),
                    )
                else:
                    raise InvalidVisitorEvent(
                        "acknowledged_jurisdictions must be a tuple of "
                        "jurisdiction codes (e.g., ('GDPR', 'PECR'))"
                    )
            bad = [
                j for j in self.acknowledged_jurisdictions
                if j not in VALID_JURISDICTIONS
            ]
            if bad:
                raise InvalidVisitorEvent(
                    f"acknowledged_jurisdictions contains unknown regime(s) "
                    f"{bad}; must be subset of {VALID_JURISDICTIONS}"
                )
        # ★ CONSENT-GATED ACTIVATION INVARIANT ★
        # Activation requires jurisdiction acknowledgement.
        if self.is_active:
            if not self.acknowledged_jurisdiction:
                raise JurisdictionAcknowledgementRequired(
                    "Activating a visitor-identification provider requires "
                    "acknowledged_jurisdiction=True (privacy-regime compliance — "
                    "GDPR/CCPA/PECR/LGPD)"
                )
            if not (
                isinstance(self.jurisdiction_acknowledgement_text, str)
                and self.jurisdiction_acknowledgement_text.strip()
            ):
                raise JurisdictionAcknowledgementRequired(
                    "Activating a visitor-identification provider requires "
                    "jurisdiction_acknowledgement_text (operator's verbatim "
                    "acknowledgement of the privacy implications)"
                )


@dataclass
class AnonymousVisitorEvent:
    """A raw page-visit emission before any entity identification.

    Privacy-safe by construction: stores only ``visitor_ip_address_hash`` — a
    hash, never a raw IP. The hash field is required and must be a non-empty
    string. Derive it with :func:`hash_ip` at the ingestion edge so the raw IP
    never reaches this model.

    Promote to :class:`IdentifiedVisitorEvent` once a provider resolves the
    visitor to a known entity.
    """

    event_id: str
    tenant_id: str
    visitor_ip_address_hash: str  # privacy-safe: hash, not raw IP
    visited_url: str
    page_visited_path: str
    observed_at: datetime
    user_agent: Optional[str] = None
    referrer: Optional[str] = None
    # Optional governance tag block
    scope: str = "tenant"
    signal_type: str = "anonymous_visitor"
    attribution: str = ""
    uncertainty: str = "high"

    def __post_init__(self) -> None:
        if not isinstance(self.visitor_ip_address_hash, str) or not self.visitor_ip_address_hash:
            raise InvalidVisitorEvent(
                "visitor_ip_address_hash required (store a hash, never a raw IP)"
            )
        if self.scope not in VALID_SCOPES:
            raise InvalidVisitorEvent(
                f"scope must be one of {VALID_SCOPES}; got {self.scope!r}"
            )
        if self.uncertainty not in VALID_UNCERTAINTY:
            raise InvalidVisitorEvent(
                f"uncertainty must be one of {VALID_UNCERTAINTY}; "
                f"got {self.uncertainty!r}"
            )


@dataclass
class IdentifiedVisitorEvent:
    """A visit after the visitor has been resolved to a known entity.

    Standalone privacy-safe record: it back-links to the triggering
    :class:`AnonymousVisitorEvent` via ``anonymous_event_id`` and carries an
    ``identification_confidence`` in ``[0, 1]``. It does not carry the raw IP —
    only the resolved identity (``identified_entity_id``) and the originating
    anonymous event's id.
    """

    event_id: str
    tenant_id: str
    identified_entity_id: str
    observed_at: datetime
    identification_confidence: float = 0.5
    page_visited_path: str = ""
    anonymous_event_id: Optional[str] = None  # back-link to the AnonymousVisitorEvent
    # Optional governance tag block
    scope: str = "tenant"
    signal_type: str = "identified_visitor"
    attribution: str = ""
    uncertainty: str = "medium"

    def __post_init__(self) -> None:
        if not (0.0 <= float(self.identification_confidence) <= 1.0):
            raise InvalidVisitorEvent(
                f"identification_confidence must be in [0,1] "
                f"(got {self.identification_confidence})"
            )
        if not isinstance(self.page_visited_path, str):
            raise InvalidVisitorEvent(
                f"page_visited_path must be a string; "
                f"got {type(self.page_visited_path).__name__}"
            )
        if self.scope not in VALID_SCOPES:
            raise InvalidVisitorEvent(
                f"scope must be one of {VALID_SCOPES}; got {self.scope!r}"
            )
        if self.uncertainty not in VALID_UNCERTAINTY:
            raise InvalidVisitorEvent(
                f"uncertainty must be one of {VALID_UNCERTAINTY}; "
                f"got {self.uncertainty!r}"
            )
