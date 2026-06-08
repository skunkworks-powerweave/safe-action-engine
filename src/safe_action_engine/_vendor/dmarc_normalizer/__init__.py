"""dmarc-policy-normalizer — email-authentication alignment + DMARC policy normalization.

Public API:

    from dmarc_normalizer import (
        DMARCPolicy, normalize_dmarc_policy,
        AlignmentChecker, AuthAlignmentResult, InvalidAlignmentResult,
        DnspythonResolver,
    )

See ``docs/API.md`` for the full reference and ``examples/minimal`` for a
runnable quickstart.
"""
from __future__ import annotations

from .checker import AlignmentChecker
from .policy import DMARCPolicy, normalize_dmarc_policy
from .resolver import DnspythonResolver
from .result import AuthAlignmentResult, InvalidAlignmentResult

__all__ = [
    "DMARCPolicy",
    "normalize_dmarc_policy",
    "AlignmentChecker",
    "AuthAlignmentResult",
    "InvalidAlignmentResult",
    "DnspythonResolver",
]

__version__ = "1.0.0"
