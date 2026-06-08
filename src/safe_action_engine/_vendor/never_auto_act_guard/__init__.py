"""never-auto-act-guard — a record can't enter a consequential state unsigned.

Public API:

    from never_auto_act_guard import (
        SignoffGatedRecord, signoff_gated, SignoffRequired,
        DEFAULT_REQUIRED_SIGNOFF_FIELDS, DEFAULT_VERBATIM_MIN_LENGTH,
    )

Domain-neutral: which statuses are "gated" and which sign-off fields are
required are declared per record class — there is no hard-coded vocabulary.
See ``docs/API.md`` and ``examples/minimal``.
"""
from __future__ import annotations

from .guard import (
    DEFAULT_REQUIRED_SIGNOFF_FIELDS,
    DEFAULT_VERBATIM_MIN_LENGTH,
    SignoffGatedRecord,
    SignoffRequired,
    signoff_gated,
)

__all__ = [
    "SignoffGatedRecord",
    "signoff_gated",
    "SignoffRequired",
    "DEFAULT_REQUIRED_SIGNOFF_FIELDS",
    "DEFAULT_VERBATIM_MIN_LENGTH",
]

__version__ = "1.0.0"
