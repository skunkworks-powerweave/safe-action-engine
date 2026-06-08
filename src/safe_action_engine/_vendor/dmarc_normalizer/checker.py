"""Email-authentication alignment checker.

``AlignmentChecker`` performs direct DNS lookups for SPF / DKIM / DMARC records
of a sending domain and reports whether each mechanism is aligned, plus the
canonical DMARC policy parsed from the DMARC TXT record. No vendor API is
involved — the DNS resolver is an injected seam (see ``resolver.py``).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from .policy import normalize_dmarc_policy
from .result import AuthAlignmentResult

# Common DKIM selector hints (may be overridden per check).
_COMMON_DKIM_SELECTORS = ("default", "google", "selector1", "selector2", "k1")


class AlignmentChecker:
    """Direct DNS lookups for SPF / DKIM / DMARC alignment (no vendor API)."""

    source_id = "dns_alignment"

    def __init__(
        self,
        resolver: Optional[Any] = None,
        dkim_selectors: Optional[Sequence[str]] = None,
    ) -> None:
        """``resolver`` may be a :class:`dmarc_normalizer.resolver.DnspythonResolver`,
        any object exposing ``resolve(name, rdtype) -> list[str]``, or ``None``.

        When ``None``, every lookup returns ``[]`` and the verdict is "not
        aligned" — useful for tests and offline contexts.
        """
        self.resolver = resolver
        self.dkim_selectors = (
            tuple(dkim_selectors) if dkim_selectors else _COMMON_DKIM_SELECTORS
        )
        self._last_success_at: Optional[datetime] = None

    def _resolve(self, name: str, rdtype: str = "TXT") -> List[str]:
        """Resolve a DNS name. Returns a list of decoded TXT/A/CNAME strings.

        Production routes through ``self.resolver`` when one is supplied; raising
        any exception is treated as "record absent" and yields an empty list.
        """
        if self.resolver is None:
            return []
        try:
            answers = self.resolver.resolve(name, rdtype)
        except Exception:
            return []
        out: List[str] = []
        for a in answers:
            if hasattr(a, "to_text"):
                out.append(a.to_text())
            else:
                out.append(str(a))
        return out

    def check_alignment(self, sending_domain: str) -> AuthAlignmentResult:
        """Look up SPF / DKIM / DMARC records and return an alignment verdict."""
        spf_records = self._resolve(sending_domain, "TXT")
        spf_aligned = any("v=spf1" in r.lower() for r in spf_records)

        dmarc_records = self._resolve("_dmarc." + sending_domain, "TXT")
        dmarc_aligned = any("v=dmarc1" in r.lower() for r in dmarc_records)

        # Probe common DKIM selectors; if any selector returns a v=DKIM1 record,
        # treat DKIM as aligned.
        dkim_aligned = False
        dkim_records: Dict[str, List[str]] = {}
        for selector in self.dkim_selectors:
            recs = self._resolve(
                selector + "._domainkey." + sending_domain, "TXT"
            )
            if recs:
                dkim_records[selector] = recs
                if any("v=dkim1" in r.lower() for r in recs):
                    dkim_aligned = True

        # Direct DNS cannot compute a true DMARC alignment *rate* (that requires
        # aggregate report ingestion). We approximate: aligned → 1.0, else 0.0.
        dmarc_alignment_rate = 1.0 if dmarc_aligned else 0.0

        # Extract a DMARC policy from the raw TXT record (looking for `p=<value>;`)
        # and normalize via the canonical mapper.
        raw_policy: Optional[str] = None
        for r in dmarc_records:
            lower = r.lower()
            idx = lower.find("p=")
            if idx >= 0:
                tail = lower[idx + 2:].split(";", 1)[0].strip().strip("\"")
                if tail:
                    raw_policy = tail
                    break

        self._last_success_at = datetime.now(timezone.utc)
        return AuthAlignmentResult(
            checked_domain=sending_domain,
            spf_aligned=spf_aligned,
            dkim_aligned=dkim_aligned,
            dmarc_aligned=dmarc_aligned,
            dmarc_alignment_rate=dmarc_alignment_rate,
            observed_at=datetime.now(timezone.utc),
            raw_dns_records={
                "spf": spf_records,
                "dmarc": dmarc_records,
                "dkim": dkim_records,
                "dmarc_policy": normalize_dmarc_policy(raw_policy),
            },
            source=self.source_id,
        )

    def health_check(self) -> Dict[str, Any]:
        """Lightweight readiness probe describing the configured resolver."""
        return {
            "source_id": self.source_id,
            "available": self.resolver is not None,
            "mode": "direct_dns",
            "dkim_selectors_probed": list(self.dkim_selectors),
            "last_success_at": (
                self._last_success_at.isoformat()
                if self._last_success_at
                else None
            ),
        }
