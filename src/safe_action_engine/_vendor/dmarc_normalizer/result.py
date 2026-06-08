"""The value object returned by an alignment check.

``AuthAlignmentResult`` holds the boolean SPF / DKIM / DMARC alignment flags,
an approximate DMARC alignment rate in ``[0, 1]``, the normalized DMARC policy,
and the raw TXT records that produced the verdict (kept for audit/replay).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict


class InvalidAlignmentResult(ValueError):
    """Raised when an :class:`AuthAlignmentResult` is constructed out of range."""


@dataclass
class AuthAlignmentResult:
    """SPF/DKIM/DMARC alignment check result for a sending domain."""

    checked_domain: str
    spf_aligned: bool
    dkim_aligned: bool
    dmarc_aligned: bool
    dmarc_alignment_rate: float  # [0,1]
    observed_at: datetime
    raw_dns_records: Dict[str, Any] = field(default_factory=dict)
    source: str = ""

    def __post_init__(self) -> None:
        if not (0.0 <= self.dmarc_alignment_rate <= 1.0):
            raise InvalidAlignmentResult(
                f"dmarc_alignment_rate must be in [0,1]; "
                f"got {self.dmarc_alignment_rate}"
            )

    @property
    def dmarc_policy(self) -> str:
        """Canonical DMARC policy parsed from the raw DMARC TXT record."""
        return self.raw_dns_records.get("dmarc_policy", "unknown")

    @property
    def fully_aligned(self) -> bool:
        """True only when SPF, DKIM, and DMARC are all aligned."""
        return self.spf_aligned and self.dkim_aligned and self.dmarc_aligned

    def to_dict(self) -> Dict[str, Any]:
        """JSON-ready dict; ``observed_at`` becomes an ISO-8601 string."""
        return {
            "checked_domain": self.checked_domain,
            "spf_aligned": self.spf_aligned,
            "dkim_aligned": self.dkim_aligned,
            "dmarc_aligned": self.dmarc_aligned,
            "dmarc_alignment_rate": self.dmarc_alignment_rate,
            "observed_at": self.observed_at.isoformat(),
            "raw_dns_records": dict(self.raw_dns_records),
            "source": self.source,
        }
