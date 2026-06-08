"""UTM parameter injection into outbound HTML message links.

Injects UTM query parameters into the qualifying links of an HTML message body
at send time, enabling downstream attribution by campaign, touch, and link
type. The link-type classifier distinguishes a call-to-action link (the anchor
carries button-like inline styling) from a footer link (the URL contains a
caller-supplied ``footer_domain`` marker) from an ordinary body link.

The footer marker is **caller-supplied** — there is no hard-coded domain or
vertical content here. Idempotent: a URL that already carries ``utm_`` params is
left untouched, and template/merge tags (``{{ ... }}``) and
``mailto:``/``tel:``/``sms:`` links are skipped. The classification regexes are
preserved byte-for-byte from the production utility this was extracted from.
"""
from __future__ import annotations

import re
from typing import Dict
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse


def slugify(text: str) -> str:
    """Convert arbitrary text to a URL-safe slug."""
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def build_utm_params(
    campaign_name: str,
    touch_number: int = 1,
    audience: str = "",
    variant: str = "",
    *,
    utm_source: str = "outbound",
    utm_medium: str = "message",
) -> Dict[str, str]:
    """Build a UTM parameter dict from outbound metadata.

    ``utm_content`` stores the base touch identifier (e.g. ``"touch_1"``).
    Link-type suffixes (``_cta``, ``_body``, ``_footer``) are appended per-link
    by :func:`apply_utm_to_html`. ``utm_source`` / ``utm_medium`` are
    caller-supplied (typically from a ``MailerConfig``). ``audience`` /
    ``variant`` are optional free-text attribution dimensions that populate
    ``utm_term`` (the first non-empty one wins).
    """
    params: Dict[str, str] = {
        "utm_source": utm_source,
        "utm_medium": utm_medium,
        "utm_campaign": slugify(campaign_name) if campaign_name else "unknown",
        "utm_content": f"touch_{touch_number}",
    }
    term = audience or variant
    if term:
        params["utm_term"] = slugify(term)
    return params


# CTA buttons: the anchor emits ``background-color:#...`` in its inline style.
_CTA_PATTERN = re.compile(r"background-color\s*:", re.IGNORECASE)

# href attribute extraction - captures the URL inside quotes.
_HREF_RE = re.compile(
    r"""(<a\b[^>]*?\bhref\s*=\s*)(["'])([^"']*?)\2""",
    re.IGNORECASE | re.DOTALL,
)

# URL schemes to skip.
_SKIP_SCHEMES = ("mailto:", "tel:", "sms:")


def _classify_link(html: str, match_start: int, url: str, footer_domain: str) -> str:
    """Determine link type from the anchor's own attributes.

    Returns a ``utm_content`` suffix: ``'_cta'``, ``'_footer'``, or ``'_body'``.
    The footer marker is caller-supplied via ``footer_domain`` — no hard-coded
    values.
    """
    tag_close = html.find(">", match_start)
    tag_text = html[match_start:tag_close + 1] if tag_close > match_start else ""

    # CTA: the anchor itself has button-like inline styling.
    if _CTA_PATTERN.search(tag_text):
        return "_cta"

    # Footer: a link whose URL contains the caller-supplied footer-domain marker.
    footer_marker = (footer_domain or "").lower().strip()
    if footer_marker and footer_marker in url.lower():
        return "_footer"

    return "_body"


def _append_utm_to_url(url: str, utm_params: Dict[str, str], suffix: str) -> str:
    """Append UTM params to a URL, preserving existing query strings + fragments."""
    parsed = urlparse(url)

    # Build the UTM dict with the link-type suffix on utm_content.
    params = dict(utm_params)
    params["utm_content"] = params.get("utm_content", "touch_1") + suffix

    # Merge with existing query params (UTM params take precedence).
    existing = parse_qs(parsed.query, keep_blank_values=True)
    for k, v in params.items():
        existing[k] = [v]

    new_query = urlencode(existing, doseq=True)
    return urlunparse((
        parsed.scheme, parsed.netloc, parsed.path,
        parsed.params, new_query, parsed.fragment,
    ))


def apply_utm_to_html(html: str, utm_params: Dict[str, str], *, footer_domain: str = "") -> str:
    """Inject UTM parameters into all qualifying links in an HTML body.

    Skips:
      - template/merge tags (``{{ ... }}``)
      - ``mailto:`` / ``tel:`` / ``sms:`` links
      - in-page anchors (``#...``) and empty hrefs
      - URLs already carrying ``utm_`` params (idempotency)
    """
    if not html or not utm_params:
        return html

    def _replace_href(match: "re.Match") -> str:
        prefix = match.group(1)
        quote = match.group(2)
        url = match.group(3)

        if "{{" in url:
            return match.group(0)

        url_lower = url.lower().strip()
        if any(url_lower.startswith(s) for s in _SKIP_SCHEMES):
            return match.group(0)

        if "utm_" in url_lower:
            return match.group(0)

        if not url or url.startswith("#"):
            return match.group(0)

        suffix = _classify_link(html, match.start(), url, footer_domain)

        new_url = _append_utm_to_url(url, utm_params, suffix)
        return f"{prefix}{quote}{new_url}{quote}"

    return _HREF_RE.sub(_replace_href, html)
