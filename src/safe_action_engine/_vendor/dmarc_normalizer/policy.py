"""Canonical DMARC policy enum + a single vendor-string normalizer.

Different DNS providers, monitoring vendors, and parsing libraries each render
the DMARC ``p=`` field differently — some upper-case it, some pass the raw
``p=reject`` token through verbatim, some report a single-letter code. This
module pins four canonical values (``NONE`` / ``QUARANTINE`` / ``REJECT`` /
``UNKNOWN``) and exposes ``normalize_dmarc_policy`` as the single point-of-truth
mapper, so downstream code can always switch on one of exactly four strings
(lower-case, never ``None``).
"""
from __future__ import annotations

from typing import Any, Dict


class DMARCPolicy:
    """Canonical lowercase DMARC policy values.

    Callers that interpret a vendor's DMARC policy field SHOULD route the raw
    string through :func:`normalize_dmarc_policy` so the resulting value is
    always one of these four (lower-case enum-style strings, never ``None``).
    """

    NONE = "none"
    QUARANTINE = "quarantine"
    REJECT = "reject"
    UNKNOWN = "unknown"  # vendor did not report or value unrecognized

    ALL = (NONE, QUARANTINE, REJECT, UNKNOWN)


# Vendor → canonical mapping. Keys are lowercased, stripped vendor strings.
_DMARC_POLICY_ALIASES: Dict[str, str] = {
    # RFC 7489 canonical values
    "none": DMARCPolicy.NONE,
    "quarantine": DMARCPolicy.QUARANTINE,
    "reject": DMARCPolicy.REJECT,
    # Common vendor variants
    "p=none": DMARCPolicy.NONE,
    "p=quarantine": DMARCPolicy.QUARANTINE,
    "p=reject": DMARCPolicy.REJECT,
    "monitor": DMARCPolicy.NONE,
    "monitoring": DMARCPolicy.NONE,
    "n": DMARCPolicy.NONE,
    "q": DMARCPolicy.QUARANTINE,
    "r": DMARCPolicy.REJECT,
    "": DMARCPolicy.UNKNOWN,
    "unspecified": DMARCPolicy.UNKNOWN,
}


def normalize_dmarc_policy(raw: Any) -> str:
    """Map any vendor DMARC policy string to a canonical lowercase value.

    Returns ``DMARCPolicy.UNKNOWN`` for ``None`` / numeric / unrecognized
    inputs so the downstream consumer can safely switch on the value.
    """
    if raw is None:
        return DMARCPolicy.UNKNOWN
    s = str(raw).strip().lower()
    if not s:
        return DMARCPolicy.UNKNOWN
    return _DMARC_POLICY_ALIASES.get(s, DMARCPolicy.UNKNOWN)
