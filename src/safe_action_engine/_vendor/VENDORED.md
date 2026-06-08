# Vendored primitives

This engine is a **composition spine**: it vendors the standalone repos it wires
together so a fork is self-contained (no private index required). Each is
MIT-licensed.

| Vendored package | Source repo | Version | Role in the spine |
|------------------|-------------|---------|-------------------|
| `outbound_preflight_gates` | `outbound-preflight-gates` | 1.0.0 | generic fail-closed preflight gates (format, footer, send-window, do-not-contact, recipient-issue, cadence, idempotency) |
| `multichannel_preflight` | `multichannel-preflight` | 1.0.0 | per-channel statutory gates (LinkedIn cadence, WhatsApp 24h window, SMS quiet hours, social daily cap) |
| `byoi_provider_kit` | `byoi-provider-kit` | 1.0.0 | test-mode-default-safe provider resolution + the typed `blocked` Result (the "suppressed, not dropped" record) |
| `safe_transactional_mailer` | `safe-transactional-mailer` | 1.0.0 | default-safe transactional dispatcher (test-mode redirect; never accidental delivery) |
| `dmarc_normalizer` | `dmarc-policy-normalizer` | 1.0.0 | optional email-authentication alignment + DMARC policy normalization (deliverability check) |
| `bandit_strategies` | `multi-armed-bandit-strategies` | 1.0.0 | optional variant selection over `{arm_id: {successes, failures}}` |
| `gdpr_safe_visitor_models` | `gdpr-safe-visitor-models` | 1.0.0 | consent-gated activation invariant surfaced in the moat-status report |
| `never_auto_act_guard` | `never-auto-act-guard` | 1.0.0 | the sign-off gate surfaced in the moat-status report |

## The one adjustment

`bandit_strategies` is the only vendored package whose intra-package imports were
written as **absolute** (`from bandit_strategies.base import ...`). Absolute
self-imports do not resolve when a package is relocated under `_vendor/`, so those
import statements were mechanically rewritten to **relative** form
(`from .base import ...`) in `registry.py`, `random_baseline.py`, `ucb1.py`,
`epsilon_greedy.py`, and `thompson_sampling.py`. This is an *import-path* change
only — no logic, no behavior, no public API changed. The other seven packages
already used relative imports and were vendored byte-for-byte.

**Re-sync:** copy `src/<pkg>/` from the upstream repo over the matching folder
here, then (for `bandit_strategies` only) re-apply the absolute→relative import
rewrite above and re-run this repo's tests. Do not otherwise hand-edit vendored
files.
