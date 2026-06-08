# Architecture

`safe-action-engine` is a **composition spine**: a thin orchestration layer (`engine.py`) over eight vendored primitives. The novel part is the wiring — the order and inline-ness of the gates, and the test-mode-first resolution — not any single primitive.

## Module map

| Module | Responsibility |
|--------|----------------|
| `safe_action_engine/engine.py` | `SafeActionEngine` (the chokepoint) + the typed `SuppressionEvent` / `SafeActionResult` records + the internal `_SideEffectAuthorization` gated record. |
| `safe_action_engine/__init__.py` | Public API: the facade + its records, plus re-exports of the inputs you build (`Message`, `ProviderRegistry`, `PreflightPolicy`, `ChannelCadenceState`) and the verdict surface. |
| `_vendor/outbound_preflight_gates` | The seven generic fail-closed gates + `PreflightEngine` / `PreflightPolicy` / `GateResult`. |
| `_vendor/multichannel_preflight` | The four per-channel statutory gates (LinkedIn cadence, WhatsApp 24h window, SMS quiet hours, social daily cap). |
| `_vendor/byoi_provider_kit` | Test-mode-default-safe provider resolution; the `NullProvider` + the typed `blocked` `Result` (the "suppressed, not dropped" record). |
| `_vendor/safe_transactional_mailer` | The default-safe transactional dispatcher pattern (test-mode redirect; never accidental delivery). |
| `_vendor/dmarc_normalizer` | The optional deliverability check — SPF/DKIM/DMARC alignment + normalized DMARC policy. |
| `_vendor/bandit_strategies` | The optional variant selection over `{arm_id: {successes, failures}}`. |
| `_vendor/gdpr_safe_visitor_models` | The consent-gated activation invariant surfaced in `moat_status`. |
| `_vendor/never_auto_act_guard` | The human sign-off gate surfaced in `moat_status` and enforced by `authorize()`. |

## The send flow (the hot path)

```
send(channel, message, provider_id?, preflight_action?, channel_gate_kwargs?, ...)
   │
   ├─ 1. preflight_action supplied?  ── PreflightEngine (7 fail-closed gates) ──┐
   │        └─ first failing gate ⇒ SuppressionEvent(stage="preflight") ────────┤ (block | defer)
   │                                                                            │
   ├─ 2. channel ∈ {linkedin, whatsapp, sms, social}?                           │
   │        └─ per-channel gate fails ⇒ SuppressionEvent(stage="channel_gate") ─┤ (defer)
   │           (email has no per-channel gate → proceeds)                        │
   │                                                                            │
   ├─ 3. registry.resolve(channel, provider_id)  ── TEST-MODE GATE RUNS FIRST ──┤
   │        └─ test mode ⇒ NullProvider (never touches the real registry)        │
   │                                                                            │
   └─ 4. provider.send(message) ⇒ typed Result                                  │
            ├─ result.is_blocked  ⇒ SuppressionEvent(stage="test_mode") ────────┤ (block)
            ├─ status == "sent"   ⇒ SafeActionResult(outcome="dispatched") ──────┘  reached world
            └─ status != "sent"   ⇒ SafeActionResult(outcome="recorded")            dry-run record
```

Two invariants make this a *spine* rather than a wrapper: **the gates precede resolution, and resolution is test-mode-first** (a misconfigured real provider cannot send while the gate is closed, because the registry of real providers is never consulted in test mode), and **a block is never a silent drop** (every blocked/deferred branch produces a typed `SuppressionEvent`, never `None`, never a raised exception the caller could swallow into a send).

## Seams (injection points)

| Seam | How to use it |
|------|----------------|
| `registry` (`ProviderRegistry`) | Where your real, opt-in providers are registered. In test mode the registry is never consulted; out of test mode `resolve(channel, provider_id)` returns your adapter. The only network IO in a provider lives behind the adapter's own transport. |
| `test_mode_predicate` | Zero-arg `() -> bool` overriding the env-var gate. Forwarded to the registry so a *single* source of truth decides "are we allowed to actually send". Defaults to the env-var check (`PROVIDER_TEST_MODE != "false"`). |
| `policy` (`PreflightPolicy`) | The caller's generic-gate config: legal-footer markers, send window + timezone, cadence gap. All caller-supplied — the engine encodes no jurisdiction or business rule. |
| `dnc_check` | Injectable `(entity, recipient) -> (blocked, reasons)` do-not-contact check. Omit it and the do-not-contact gate **defers** (fail-closed). |
| `now` / `today` | Injectable clocks on `send` / `preflight` for deterministic send-window + cadence tests. |
| `channel_gate_kwargs` | Per-channel gate inputs forwarded verbatim (e.g. `recipient_timezone` for SMS, `last_inbound_at` for WhatsApp, `platform` + `daily_dispatch_count` for social). |
| `check_deliverability(domain, resolver=...)` | The DNS `resolver` is an injected seam (any `resolve(name, rdtype) -> list[str]`). `None` → offline, fail-closed ("not aligned"). |
| Transport (provider-side) | A provider adapter's own network IO. The vendored `TransportProvider` keeps it behind a `transport` callable that defaults to `None` (dry-run/record). |

## Design invariants

- **Gates are the send** — there is no code path that resolves a provider or dispatches while skipping the preflight + per-channel gates.
- **Test-mode-first** — the safe default is `don't send`; only the literal `"false"` opt-in opens the gate, and the gate runs *before* the real registry is consulted.
- **Suppression is first-class** — a blocked/deferred action returns a normal `SafeActionResult` with `outcome="suppressed"` and a typed `SuppressionEvent`; it is never an exception the caller can convert into a send.
- **Offline-exercisable** — zero third-party deps for the engine; the full flow (gates, suppression, dry-run dispatch, deliverability, variant pick, moat-status) runs in-process (see the tests).
- **The moat-status probes prove, not assert** — `jurisdiction_acknowledgement` and `never_auto_act` are reported armed by actually constructing the gated records and confirming they raise, so a regression that loosened a guard flips the report to `armed: False`.
