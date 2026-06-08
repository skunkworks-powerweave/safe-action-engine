"""DNS resolver seam.

The alignment checker never imports a DNS library directly. It calls a
``resolve(name, rdtype) -> list[str]`` function that you inject. Three options:

1. **Inject nothing** (``resolver=None``) — every lookup returns ``[]`` and the
   verdict is "not aligned". Useful in tests and offline contexts.
2. **Inject your own callable** — any object/function with the signature
   ``resolve(name: str, rdtype: str) -> list[str]`` (e.g. a fake returning
   canned TXT records).
3. **Inject** :class:`DnspythonResolver` — a thin wrapper around the optional
   ``dnspython`` package for real network lookups.

The wrapper degrades open: if ``dnspython`` is not installed, constructing
:class:`DnspythonResolver` raises a clear ``ImportError`` telling you to
``pip install dmarc-policy-normalizer[dns]``; any lookup error at query time is
treated as "record absent" and yields an empty list.
"""
from __future__ import annotations

from typing import Any, List, Optional

try:  # optional dependency — degrade-open seam
    import dns.resolver as _dns_resolver  # type: ignore
except Exception:  # pragma: no cover - exercised only when dnspython absent
    _dns_resolver = None


class DnspythonResolver:
    """Resolve DNS TXT (and other) records via the optional ``dnspython`` package.

    Construct this only when ``dnspython`` is installed
    (``pip install dmarc-policy-normalizer[dns]``). Pass an instance as the
    ``resolver`` argument to :class:`dmarc_normalizer.checker.AlignmentChecker`.

    Any exception raised during a lookup (NXDOMAIN, timeout, no-answer, …) is
    swallowed and treated as "record absent", returning an empty list — the
    same contract a missing record yields.
    """

    def __init__(self, resolver: Optional[Any] = None) -> None:
        if _dns_resolver is None:
            raise ImportError(
                "dnspython is not installed. Install it with "
                "`pip install dmarc-policy-normalizer[dns]`, or inject your "
                "own resolve(name, rdtype) callable instead."
            )
        self._resolver = resolver if resolver is not None else _dns_resolver.Resolver()

    def resolve(self, name: str, rdtype: str = "TXT") -> List[str]:
        try:
            answers = self._resolver.resolve(name, rdtype)
        except Exception:
            return []
        out: List[str] = []
        for a in answers:
            if hasattr(a, "to_text"):
                out.append(a.to_text())
            else:
                out.append(str(a))
        return out
