# The moat: outbound that's safe by construction

**Every external side-effect is fail-closed, test-mode-by-default, and auditably suppressed; reaching the outside world requires an explicit literal opt-in — nothing sends by accident, and what's blocked is recorded, not dropped.**

## The problem

Connecting code to a real provider is a weekend project. Operating that connection against real recipients is not — and the gap is where teams get hurt:

- a message goes out **at the wrong local time** (statutory quiet hours, a closed send window) and triggers a complaint or a regulatory finding;
- a message reaches **someone who opted out** because suppression was a convention checked in one path and forgotten in another;
- a deploy or a copied `.env` **flips the system into sending for real** when nobody intended it — a single unexpected config value is all it takes;
- a blocked attempt is **silently dropped**, so after an incident there is no record of what the system chose not to do, or why.

Each of these is usually patched per-feature, late, inconsistently — a check here, a flag there, a log line that hopefully fires.

## The structural advantage

`safe-action-engine` makes four safety properties **load-bearing structure on the hot path** — they are the `send` function, not decorations around it. A side-effect physically cannot:

- skip the generic fail-closed gates or the per-channel statutory gate (the gates precede provider resolution);
- reach a real provider while the system is in its safe default (resolution is **test-mode-first** — the registry of real providers is never even consulted in test mode, so a misconfigured provider cannot send by accident);
- leave the safe default without an **explicit, exact, literal opt-in** (`"false"` and nothing else — a typo, an unset variable, `"true"`, `"FALSE"`, `"0"`, `""` all resolve to *don't send*);
- be blocked **silently** — every suppression is a typed, frozen `SuppressionEvent` carrying a disposition (`block` = fix the action, `defer` = retry later) and a reason code.

Because the gates *are* the chokepoint, you cannot add a new send path that quietly bypasses them — there is one door, and it is fail-closed.

## Why it is hard to replicate

The individual pieces aren't exotic; the **assembled discipline** is. Reproducing it means building a fail-closed preflight engine (where an unconfigured check *defers* instead of passing), a set of statutory per-channel gates (TCPA quiet hours from a recipient's IANA timezone, the WhatsApp 24h window, per-platform anti-spam caps), a test-mode gate whose only disarm is one exact literal *and which runs before the real registry is touched*, and a typed suppression record that is never a silent drop and never an exception — then wiring them so no path skips a gate, and proving it with adversarial tests (open the opt-in and confirm a failing channel gate *still* suppresses; confirm a misconfigured provider cannot send in test mode). That is weeks of careful, consequence-sensitive work. Forking inherits it in an afternoon.

## The introspection surface

`moat_status()` answers "is this engine safe right now?" without reading code. It reports four invariants, each with `armed` + a short `detail`:

- **`test_mode_default_safe`** — armed whenever real dispatch is *not* enabled. The only way to disarm it is the explicit literal opt-in; the report never lies about the posture (open the gate and it flips to `armed: False`).
- **`fail_closed_preflight`** — the generic gate set is wired and the do-not-contact gate defers when unconfigured.
- **`jurisdiction_acknowledgement`** — the consent-gated activation invariant (a tracker cannot be turned on without an explicit privacy-regime acknowledgement) is *proved live*.
- **`never_auto_act`** — the human sign-off guard (a record cannot enter a consequential status without a substantive verbatim rationale + a responsible owner) is *proved live*.

The last two are not asserted — the probes construct the gated records and confirm they raise — so a regression that loosened either guard would surface as `armed: False`.

## Where it pays off most

Any product that sends to real people under rules it must answer for — outbound communications, notifications, regulated messaging, anything where "the system sent that" must be defensible. The suppression trail turns "why didn't this go out?" into a typed, queryable record, and the test-mode default turns "we accidentally sent to production" into a state you have to *deliberately* leave.
