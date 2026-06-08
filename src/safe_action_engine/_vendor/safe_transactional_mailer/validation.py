"""Recipient-address format validation — a fail-closed gate before any send.

A single compiled regular expression gates the recipient and sender addresses.
The pattern is RFC-5322-ish (it does not attempt full RFC compliance — it
rejects the malformed shapes that real outbound paths must never attempt: a
missing ``@``, a missing top-level domain, embedded whitespace). The regex is
preserved byte-for-byte from the production mailer it was extracted from.

The gate is **fail-closed**: an address that does not match is rejected and the
send is refused, never silently passed through.
"""
from __future__ import annotations

import re

#: RFC-5322-ish address shape: local-part ``@`` domain ``.`` TLD (>=2 chars),
#: anchored, no embedded whitespace. Preserved byte-for-byte from the source.
_VALID_ADDRESS_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")


def is_valid_address(address: str) -> bool:
    """Return ``True`` iff ``address`` (after stripping) matches the format gate.

    Rejects ``None``-ish input, addresses with no ``@``, no dotted TLD, or
    embedded spaces. This is the same check the mailer applies before every
    send; callers may use it directly to pre-validate.
    """
    if not address:
        return False
    return bool(_VALID_ADDRESS_RE.match(address.strip()))
