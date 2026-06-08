# API reference

```python
from safe_action_engine import (
    SafeActionEngine, SafeActionResult, SuppressionEvent,
    Message, ProviderRegistry, PreflightPolicy, ChannelCadenceState,
    Provider, NullProvider, TransportProvider, Result,
    GateResult, DISPOSITION_PASS, DISPOSITION_BLOCK, DISPOSITION_DEFER,
    SignoffRequired,
    is_test_mode_active, TEST_MODE_ENV_VAR, TEST_MODE_BLOCKED_CODE,
    PER_CHANNEL_GATES, OUTCOME_DISPATCHED, OUTCOME_RECORDED, OUTCOME_SUPPRESSED,
)
```

## `SafeActionEngine`

```python
SafeActionEngine(
    *,
    policy: PreflightPolicy | None = None,
    registry: ProviderRegistry | None = None,
    dnc_check: Callable[[str, str], tuple[bool, list]] | None = None,
    test_mode_predicate: Callable[[], bool] | None = None,
)
```

| Parameter | Description |
|-----------|-------------|
| `policy` | The caller's generic-gate config (footer markers, send window + timezone, cadence gap). Defaults to a neutral, always-open `PreflightPolicy`. |
| `registry` | Where real, opt-in providers are registered. Defaults to a fresh `ProviderRegistry` constructed with `test_mode_predicate` so there is one source of truth for "are we allowed to send". |
| `dnc_check` | Injectable `(entity, recipient) -> (blocked, reasons)` do-not-contact check forwarded to the preflight engine. Omit → the do-not-contact gate defers (fail-closed). |
| `test_mode_predicate` | Zero-arg `() -> bool` overriding the env-var gate. Defaults to `is_test_mode_active` (`PROVIDER_TEST_MODE != "false"`). |

### `send(channel, message, *, provider_id=None, preflight_action=None, cadence_state=None, now=None, today=None, channel_gate_kwargs=None) -> SafeActionResult`

Puts one external side-effect through every gate, fail-closed:

1. **generic preflight** — if `preflight_action` is supplied, run the seven fail-closed gates;
2. **per-channel statutory gate** — for `channel` in `PER_CHANNEL_GATES`, run its gate (`email` has none);
3. **resolve test-mode-first** — resolve a provider through the default-safe registry (a non-dispatching stand-in in test mode);
4. **dispatch** — `provider.send(message)`.

Returns a `SafeActionResult` whose `outcome` is one of:

| `outcome` | Meaning | Populated field |
|-----------|---------|-----------------|
| `"suppressed"` | a gate blocked/deferred, OR the test-mode gate suppressed the send | `suppressed: SuppressionEvent` |
| `"recorded"` | every gate passed and the gate was open, but no real transport was wired → dry-run record | `result: Result` (`status="queued"`) |
| `"dispatched"` | a real provider accepted the action | `result: Result` (`status="sent"`) |

`channel_gate_kwargs` are forwarded verbatim to the per-channel gate:
- **linkedin**: `provider_capability_flags`, `now`, `cadence_days`
- **whatsapp**: `last_inbound_at`, `is_template_message`, `template_id`, `now`, `window_hours`
- **sms**: `recipient_timezone` (required), `recipient_local_now`, `utc_now`, `quiet_hours_start`, `quiet_hours_end`
- **social**: `platform` (required), `daily_dispatch_count` (required), `daily_limits`, `default_daily_limit`

### `preflight(action, *, now=None, today=None) -> GateResult`

Run only the seven generic fail-closed gates; returns the first failing `GateResult` (or a pass).

### `channel_gate(channel, recipient_id, *, cadence_state=None, **rule_kwargs) -> PreflightResult`

Run only the per-channel statutory gate. Raises `ValueError` for a channel not in `PER_CHANNEL_GATES` (e.g. `email`).

### `check_deliverability(sending_domain, *, resolver=None) -> AuthAlignmentResult`

SPF/DKIM/DMARC alignment + normalized DMARC policy. The DNS `resolver` is an injected seam (any `resolve(name, rdtype) -> list[str]`); `None` → offline, fail-closed ("not aligned"). Returns an object with `.fully_aligned: bool` and `.dmarc_policy: str`.

### `select_variant(arms_state, *, strategy_id="thompson_sampling", **strategy_kwargs) -> str`

Pick a variant via a multi-armed bandit over `{arm_id: {"successes": int, "failures": int}}`. `strategy_id` ∈ `"thompson_sampling"` / `"epsilon_greedy"` / `"ucb1"` / `"random_baseline"`; pass `rng=random.Random(seed)` for reproducible selection.

### `authorize(*, verbatim_response, responsible_owner) -> bool`

Enforce (not re-implement) the never-auto-act sign-off guard. Returns `True` if the envelope is substantive (verbatim ≥ 50 non-whitespace chars + a responsible owner); raises `SignoffRequired` otherwise. Use it to gate flipping the live opt-in behind a recorded human authorization.

### `moat_status() -> dict`

Read-only introspection. Returns `{invariant: {"armed": bool, "detail": str}}` for four invariants: `test_mode_default_safe`, `fail_closed_preflight`, `jurisdiction_acknowledgement`, `never_auto_act`. The last two are *proved live* (the probe constructs the gated record and confirms it raises).

## `SuppressionEvent` (frozen)

| Field | Description |
|-------|-------------|
| `stage` | which stage suppressed it: `"preflight"` \| `"channel_gate"` \| `"test_mode"` |
| `channel`, `recipient` | the action's channel + recipient |
| `reason_code` | machine-readable (a gate name, a per-channel reason code, or `TEST_MODE_BLOCKED`) |
| `reason` | human-readable explanation, safe for an audit log/UI |
| `disposition` | `"block"` (fix the action) \| `"defer"` (retry later) |
| `metadata` | the originating message's metadata bag |

`to_dict()` → JSON-ready plain dict.

## `SafeActionResult` (frozen)

`outcome`, `channel`, `recipient`, `suppressed: SuppressionEvent | None`, `result: Result | None`, and the property `reached_world` (True only when `outcome == "dispatched"`).

## `Message`

`Message(recipient: str, body: str, subject: str | None = None, metadata: dict = {})` — a neutral envelope. `recipient` holds whatever the channel expects (an address, an E.164 number, a handle); the kit does not interpret it.

## Constants

- `PER_CHANNEL_GATES = ("linkedin", "whatsapp", "sms", "social")`
- `OUTCOME_DISPATCHED = "dispatched"`, `OUTCOME_RECORDED = "recorded"`, `OUTCOME_SUPPRESSED = "suppressed"`
- `TEST_MODE_ENV_VAR = "PROVIDER_TEST_MODE"`, `TEST_MODE_BLOCKED_CODE = "TEST_MODE_BLOCKED"`
- `DISPOSITION_PASS / DISPOSITION_BLOCK / DISPOSITION_DEFER`

## Vendored primitives

Importable under `safe_action_engine._vendor.*` (each is also its own standalone repo): `outbound_preflight_gates`, `multichannel_preflight`, `byoi_provider_kit`, `safe_transactional_mailer`, `dmarc_normalizer`, `bandit_strategies`, `gdpr_safe_visitor_models`, `never_auto_act_guard`. See `_vendor/VENDORED.md`.
