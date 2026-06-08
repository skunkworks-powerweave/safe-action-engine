# Forking this into your product

The engine is built to be embedded. You supply four things: your gate policy, your real providers (and how they reach the network), the opt-in signal, and — optionally — a DNS resolver for the deliverability check.

## 1. Configure the generic gates

```python
from safe_action_engine import PreflightPolicy, SafeActionEngine

policy = PreflightPolicy(
    timezone_name="America/New_York",
    send_window_start_hour=8, send_window_end_hour=18,   # local window actions may fire in
    min_cadence_days=7,                                   # min gap to the same recipient
    legal_name="Acme, Inc.",                              # satisfies the legal-footer gate
    mailing_address="123 Main St, Anytown",
    unsubscribe_marker="unsubscribe",
)

# Optional: a do-not-contact check. Omit it and the do-not-contact gate DEFERS
# (fail-closed). The vendored DoNotContactList is one ready-made check.
from safe_action_engine._vendor.outbound_preflight_gates import DoNotContactList
dnc = DoNotContactList(suppressed_statuses={"existing_relationship"}).evaluate

eng = SafeActionEngine(policy=policy, dnc_check=dnc)
```

You then pass the action shape you want gated as `preflight_action=` to `send`:

```python
eng.send("email", message, preflight_action={
    "sender_address": "from@acme.example",
    "recipient_address": message.recipient,
    "body": message.body,           # the legal-footer gate inspects this
    "entity": "acct-42",            # keys the do-not-contact gate
    "last_action_date": "2026-01-01",
})
```

## 2. Register your real providers + where the network IO lives

A provider is any object implementing `send(message) -> Result` and `health_check()`. The **only** network IO in the kit lives inside a provider, and the unbranded `TransportProvider` keeps it behind an injectable `transport` callable so the package imports with zero third-party deps:

```python
from safe_action_engine import Message, ProviderRegistry, Result
from safe_action_engine._vendor.byoi_provider_kit import (
    TransportProvider, TransportSendOutcome, ProviderUnavailable,
)

def http_transport(channel, message: Message, config) -> TransportSendOutcome:
    # Import the HTTP client LAZILY so the engine stays dependency-free by default.
    try:
        import requests  # or httpx
    except ImportError as exc:
        raise ImportError("install the [http] extra to use the HTTP transport") from exc
    resp = requests.post(config["url"], json={"to": message.recipient, "body": message.body},
                         timeout=10)
    if resp.status_code == 503:
        raise ProviderUnavailable("provider 503")        # → typed 'failed' Result
    return TransportSendOutcome(provider_message_id=resp.json()["id"], raw=resp.status_code)

reg = ProviderRegistry()   # default-safe: test-mode-first
reg.register("email", "acme_http",
             lambda: TransportProvider("acme_http", "email", transport=http_transport,
                                       config={"url": "https://api.acme.example/send"}))
```

Until you open the opt-in, `reg.resolve(...)` returns a non-dispatching stand-in and `acme_http` is never constructed.

## 3. Flip the opt-in — deliberately, with one literal

Real dispatch requires the env var `PROVIDER_TEST_MODE` to be the exact lowercase string `"false"`. Everything else (unset, `"true"`, `"True"`, `"FALSE"`, `"0"`, `""`) keeps the engine in its safe default.

```python
# Production deployment only:
#   export PROVIDER_TEST_MODE=false
eng = SafeActionEngine(policy=policy, registry=reg)   # reads the env var by default
```

For tests, or a non-env source of truth, inject a predicate (it is forwarded to the registry so there is a single source of truth):

```python
eng = SafeActionEngine(policy=policy, registry=reg, test_mode_predicate=lambda: not feature_flag("send_live"))
```

Consider gating the flip behind a recorded human sign-off — the engine ships the enforcement:

```python
eng.authorize(
    verbatim_response="Approved live sends for the Q1 cohort after compliance reviewed the footer and window.",
    responsible_owner="Comms Lead",
)   # raises SignoffRequired on a missing/trivial rationale
```

## 4. (Optional) Wire a resolver for the deliverability check

```python
# pip install safe-action-engine[dns]
from safe_action_engine._vendor.dmarc_normalizer import DnspythonResolver
align = eng.check_deliverability("acme.example", resolver=DnspythonResolver())
if not align.fully_aligned or align.dmarc_policy != "reject":
    ...   # hold sends from an unauthenticated domain
```

With no resolver the check runs offline and reports "not aligned" — fail-closed, so a missing resolver never falsely asserts a domain is authenticated.

## 5. Route the suppression trail

Every `send` returns a `SafeActionResult`. Persist the suppressions to your audit store:

```python
r = eng.send("sms", msg, channel_gate_kwargs={"recipient_timezone": "America/New_York"})
if r.outcome == "suppressed":
    audit_log.append(r.suppressed.to_dict())   # typed, frozen, JSON-ready — never a silent drop
    if r.suppressed.disposition == "defer":
        retry_queue.put(...)                    # 'defer' = retry later; 'block' = fix the action
```

## What NOT to change

- Don't add a send path that resolves a provider before the gates run — "gates are the send" is the point.
- Don't loosen the test-mode default to anything but the single literal `"false"` opt-in.
- Don't convert a suppression into a silent drop or a swallowed exception — keep it a typed `SuppressionEvent`.
- Don't hand-edit `_vendor/` for behavior — re-sync from the upstream repos instead (see `VENDORED.md`; only `bandit_strategies` needs the documented absolute→relative import re-apply).
