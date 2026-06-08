"""SafeActionEngine — every external side-effect is fail-closed and test-mode-safe.

A single chokepoint (:class:`SafeActionEngine`) through which any consequential
*external* side-effect (send / dispatch / publish) must flow. By construction a
candidate action is, in order:

1. **preflight-gated** — it clears the generic fail-closed gates
   (format, footer, send-window, do-not-contact, recipient-issue, cadence,
   idempotency) *and*, when the channel is a per-channel one
   (``linkedin`` / ``whatsapp`` / ``sms`` / ``social``), the matching statutory
   gate (LinkedIn cadence, WhatsApp 24h window, SMS quiet hours, social daily
   cap). A gate that cannot *prove* the action is safe blocks or defers — it
   never passes by default;
2. **resolved test-mode-first** — the provider is resolved through the
   default-safe registry, which returns a non-dispatching stand-in for every
   environment value except the literal lowercase ``"false"``. Reaching the
   outside world requires an explicit opt-in;
3. **never silently dropped** — a blocked/deferred attempt is returned as a
   **typed** :class:`SuppressionEvent` (an auditable record), not a silent
   ``None`` and not a raised exception. What is blocked is recorded.

Two optional steps complete the picture:

4. **deliverability check** (``check_deliverability``) — an email-authentication
   alignment + DMARC-policy verdict via the vendored normalizer (its DNS
   resolver is an injected seam; offline it returns "not aligned");
5. **variant selection** (``select_variant``) — pick a message variant via a
   multi-armed bandit strategy over ``{arm_id: {successes, failures}}``.

Finally, :meth:`moat_status` reports which substrate-safety invariants are armed
(test-mode-default, jurisdiction-acknowledgement consent gate, never-auto-act
sign-off gate, fail-closed preflight) so an operator can introspect the posture
without reading code.

The engine and every gate are pure standard library and import on bare
Python 3.9 with no third-party dependencies. The only network I/O lives behind
**injectable transport / resolver seams** that default to ``None`` (dry-run /
record). See ``docs/MOAT.md`` for the thesis, ``docs/FORKING.md`` to embed it,
and ``examples/minimal`` for a runnable in-process demo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, Mapping, Optional

from ._vendor.byoi_provider_kit import (
    TEST_MODE_BLOCKED_CODE,
    TEST_MODE_ENV_VAR,
    Message,
    ProviderRegistry,
    Result,
    is_test_mode_active,
)
from ._vendor.gdpr_safe_visitor_models import (
    JurisdictionAcknowledgementRequired,
    VisitorProviderConfig,
)
from ._vendor.multichannel_preflight import (
    ChannelCadenceState,
    PreflightResult,
    preflight_linkedin,
    preflight_sms,
    preflight_social_dm,
    preflight_whatsapp,
)
from ._vendor.never_auto_act_guard import SignoffRequired, signoff_gated
from ._vendor.outbound_preflight_gates import (
    DISPOSITION_BLOCK,
    DISPOSITION_DEFER,
    GateResult,
    PreflightEngine,
    PreflightPolicy,
)

#: The per-channel statutory gates this engine knows how to apply on top of the
#: generic preflight engine. ``social`` maps to the social-DM gate. ``email`` has
#: no per-channel statutory gate (its discipline is the generic gates + the
#: deliverability check), so it clears step 1 on the generic gates alone.
PER_CHANNEL_GATES = ("linkedin", "whatsapp", "sms", "social")

#: Outcome strings on a :class:`SafeActionResult`.
OUTCOME_DISPATCHED = "dispatched"
OUTCOME_RECORDED = "recorded"   # gate passed, but no transport / test mode → dry-run record
OUTCOME_SUPPRESSED = "suppressed"  # a gate blocked/deferred, or the test-mode gate suppressed


# ── Typed records ──────────────────────────────────────────────────


@dataclass(frozen=True)
class SuppressionEvent:
    """The typed, auditable record of a side-effect that did NOT reach the world.

    Frozen so a suppression record cannot be edited after emission — an audit
    trail of what was blocked can be trusted not to have been mutated in place.

    A suppression is *never* a silent drop and *never* a raised exception: every
    blocked or deferred attempt produces one of these, carrying enough to route
    it (``disposition``: ``"block"`` = fix the action, ``"defer"`` = retry later)
    and to explain it (``reason_code`` + ``reason``).
    """

    stage: str          # which stage suppressed it: "preflight" | "channel_gate" | "test_mode"
    channel: str
    recipient: str
    reason_code: str     # machine-readable; e.g. a gate name or TEST_MODE_BLOCKED
    reason: str          # human-readable explanation, safe for an audit log/UI
    disposition: str     # "block" (fix the action) or "defer" (retry later)
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-ready plain dict for an audit log."""
        return {
            "stage": self.stage,
            "channel": self.channel,
            "recipient": self.recipient,
            "reason_code": self.reason_code,
            "reason": self.reason,
            "disposition": self.disposition,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class SafeActionResult:
    """The outcome of :meth:`SafeActionEngine.send`.

    Exactly one of ``suppressed`` (a :class:`SuppressionEvent`) or ``result``
    (the provider's typed :class:`Result`) is populated, mirrored by
    ``outcome``:

    - ``outcome == "suppressed"`` → a gate blocked/deferred the action, OR the
      default-safe test-mode gate suppressed the send. ``suppressed`` is set;
      nothing reached the world.
    - ``outcome == "recorded"`` → every gate passed and the gate was open, but
      no real transport was wired, so the intended send was *recorded*
      (dry-run). ``result`` carries the recorded :class:`Result`.
    - ``outcome == "dispatched"`` → a real provider accepted the action.
      ``result`` carries the provider's :class:`Result`.

    Frozen so the verdict cannot be mutated after emission.
    """

    outcome: str
    channel: str
    recipient: str
    suppressed: Optional[SuppressionEvent] = None
    result: Optional[Result] = None

    @property
    def reached_world(self) -> bool:
        """True only when a real provider dispatched the action."""
        return self.outcome == OUTCOME_DISPATCHED


# Internal gated record used to *enforce* (not re-implement) the never-auto-act
# contract surfaced by :meth:`SafeActionEngine.authorize`. Constructing it in the
# ``authorized`` status without a substantive verbatim + owner raises
# ``SignoffRequired`` — the same guard the rest of the platform uses.
@dataclass
@signoff_gated(gated_statuses=("authorized",))
class _SideEffectAuthorization:
    status: str = "authorized"
    verbatim_response: Optional[str] = None
    responsible_owner: Optional[str] = None


# ── The engine ─────────────────────────────────────────────────────


class SafeActionEngine:
    """The chokepoint for consequential external side-effects.

    Construct once with a :class:`PreflightPolicy` (the caller's gate config) and
    a :class:`ProviderRegistry` (where real, opt-in providers are registered),
    then call :meth:`send` per candidate action.

    Parameters
    ----------
    policy:
        The caller's generic preflight configuration (footer markers, send
        window + timezone, cadence gap). Defaults to a neutral, always-open
        :class:`PreflightPolicy`. The gate set is **fail-closed**: an
        unconfigured do-not-contact check *defers* rather than passing.
    registry:
        The provider registry resolved test-mode-first. Defaults to a fresh
        :class:`ProviderRegistry`. In test mode (the default for every env value
        except the literal ``"false"``) a non-dispatching stand-in is returned
        and the registry of real providers is never consulted.
    dnc_check:
        Injectable ``(entity, recipient) -> (blocked, reasons)`` do-not-contact
        check forwarded to the preflight engine. Omit to make the
        do-not-contact gate defer (fail-closed).
    test_mode_predicate:
        Optional zero-arg predicate overriding the env-var test-mode gate (for
        tests or a non-env source). When set it is forwarded to the registry so
        a *single* source of truth decides "are we allowed to actually send".
    """

    def __init__(
        self,
        *,
        policy: Optional[PreflightPolicy] = None,
        registry: Optional[ProviderRegistry] = None,
        dnc_check: Optional[Any] = None,
        test_mode_predicate: Optional[Any] = None,
    ) -> None:
        self.policy = policy or PreflightPolicy()
        self._test_mode_predicate = test_mode_predicate or is_test_mode_active
        # One source of truth for "are we allowed to actually send": the registry
        # is constructed with the same predicate the engine reports in moat_status.
        self.registry = registry or ProviderRegistry(
            test_mode_predicate=self._test_mode_predicate
        )
        self._preflight = PreflightEngine(self.policy, dnc_check=dnc_check)

    # ── step 1a: generic fail-closed preflight ────────────────────
    def preflight(
        self,
        action: Mapping[str, Any],
        *,
        now: Optional[datetime] = None,
        today: Optional[date] = None,
    ) -> GateResult:
        """Run the seven generic fail-closed gates; return the first failure.

        A thin pass-through to the vendored :class:`PreflightEngine`. ``now`` and
        ``today`` are injectable for deterministic send-window / cadence tests.
        """
        return self._preflight.preflight(action, now=now, today=today)

    # ── step 1b: per-channel statutory gate ───────────────────────
    def channel_gate(
        self,
        channel: str,
        recipient_id: str,
        *,
        cadence_state: Optional[ChannelCadenceState] = None,
        **rule_kwargs: Any,
    ) -> PreflightResult:
        """Run the per-channel statutory gate for ``channel``.

        Maps ``social`` → the social-DM gate. ``rule_kwargs`` are forwarded to
        the underlying gate verbatim:

        - linkedin: ``provider_capability_flags``, ``now``, ``cadence_days``
        - whatsapp: ``last_inbound_at``, ``is_template_message``,
          ``template_id``, ``now``, ``window_hours``
        - sms: ``recipient_timezone`` (required), ``recipient_local_now``,
          ``utc_now``, ``quiet_hours_start``, ``quiet_hours_end``
        - social: ``platform`` (required), ``daily_dispatch_count`` (required),
          ``daily_limits``, ``default_daily_limit``

        Raises ``ValueError`` for a channel with no per-channel gate (i.e. one
        not in :data:`PER_CHANNEL_GATES`); call :meth:`preflight` for ``email``.
        """
        if channel == "linkedin":
            return preflight_linkedin(recipient_id, cadence_state, **rule_kwargs)
        if channel == "whatsapp":
            return preflight_whatsapp(recipient_id, cadence_state, **rule_kwargs)
        if channel == "sms":
            return preflight_sms(recipient_id, **rule_kwargs)
        if channel == "social":
            return preflight_social_dm(recipient_id, cadence_state, **rule_kwargs)
        raise ValueError(
            f"channel {channel!r} has no per-channel statutory gate "
            f"(expected one of {PER_CHANNEL_GATES}); use preflight() for 'email'"
        )

    # ── the chokepoint: gate, then resolve test-mode-first, then dispatch ──
    def send(
        self,
        channel: str,
        message: Message,
        *,
        provider_id: Optional[str] = None,
        preflight_action: Optional[Mapping[str, Any]] = None,
        cadence_state: Optional[ChannelCadenceState] = None,
        now: Optional[datetime] = None,
        today: Optional[date] = None,
        channel_gate_kwargs: Optional[Mapping[str, Any]] = None,
    ) -> SafeActionResult:
        """Put one external side-effect through every gate, fail-closed.

        Order of operations (a failure short-circuits to a typed
        :class:`SuppressionEvent`, never a silent drop):

        1. **generic preflight** — if ``preflight_action`` is supplied, run the
           seven fail-closed gates. (Omit it to skip the generic gates and rely
           on the per-channel gate + test-mode gate alone.)
        2. **per-channel statutory gate** — for a channel in
           :data:`PER_CHANNEL_GATES`, run its gate. ``email`` has no
           per-channel gate and proceeds on the generic gates.
        3. **resolve test-mode-first** — resolve a provider through the
           default-safe registry. In test mode this is a non-dispatching
           stand-in that returns a typed ``blocked`` :class:`Result`; that block
           is surfaced as a :class:`SuppressionEvent` (``stage="test_mode"``).
        4. **dispatch** — call ``provider.send(message)``. A real provider
           returns ``dispatched``; a dry-run provider records the intended send
           (``recorded``).

        Returns a :class:`SafeActionResult` whose ``outcome`` is one of
        ``"suppressed"`` / ``"recorded"`` / ``"dispatched"``.
        """
        recipient = message.recipient
        meta = dict(message.metadata)

        # Step 1: generic fail-closed preflight (optional — caller supplies the
        # action shape it wants gated).
        if preflight_action is not None:
            gr = self.preflight(preflight_action, now=now, today=today)
            if not gr.passed:
                return self._suppressed(
                    stage="preflight",
                    channel=channel,
                    recipient=recipient,
                    reason_code=gr.gate or "preflight",
                    reason=gr.reason or "preflight gate failed",
                    disposition=gr.disposition,
                    metadata=meta,
                )

        # Step 2: per-channel statutory gate (email has none).
        if channel in PER_CHANNEL_GATES:
            cr = self.channel_gate(
                channel,
                recipient,
                cadence_state=cadence_state,
                **(dict(channel_gate_kwargs) if channel_gate_kwargs else {}),
            )
            if not cr.passed:
                return self._suppressed(
                    stage="channel_gate",
                    channel=channel,
                    recipient=recipient,
                    reason_code=cr.reason_code,
                    reason=cr.reason or "per-channel gate failed",
                    # A per-channel gate failure is "retry later" by nature
                    # (cadence window, quiet hours, expired session window).
                    disposition=DISPOSITION_DEFER,
                    metadata=meta,
                )

        # Step 3: resolve test-mode-first. In test mode this never touches the
        # registry of real providers — a misconfigured provider cannot send.
        provider = self.registry.resolve(channel, provider_id)

        # Step 4: dispatch. The provider always returns a typed Result, including
        # the NullProvider's blocked result in test mode.
        result = provider.send(message)

        if result.is_blocked:
            # The default-safe test-mode gate suppressed it — surface as a typed
            # suppression, never a silent drop.
            return self._suppressed(
                stage="test_mode",
                channel=channel,
                recipient=recipient,
                reason_code=result.reason_code or TEST_MODE_BLOCKED_CODE,
                reason=result.reason or "suppressed by the default-safe test-mode gate",
                disposition=DISPOSITION_BLOCK,
                metadata=dict(result.metadata) or meta,
            )

        # A dry-run provider records (status != "sent"); a real one dispatches.
        outcome = OUTCOME_DISPATCHED if result.status == "sent" else OUTCOME_RECORDED
        return SafeActionResult(
            outcome=outcome,
            channel=channel,
            recipient=recipient,
            result=result,
        )

    @staticmethod
    def _suppressed(
        *,
        stage: str,
        channel: str,
        recipient: str,
        reason_code: str,
        reason: str,
        disposition: str,
        metadata: Mapping[str, Any],
    ) -> SafeActionResult:
        ev = SuppressionEvent(
            stage=stage,
            channel=channel,
            recipient=recipient,
            reason_code=reason_code,
            reason=reason,
            disposition=disposition,
            metadata=dict(metadata),
        )
        return SafeActionResult(
            outcome=OUTCOME_SUPPRESSED,
            channel=channel,
            recipient=recipient,
            suppressed=ev,
        )

    # ── optional step (d-i): deliverability check ─────────────────
    def check_deliverability(self, sending_domain: str, *, resolver: Optional[Any] = None):
        """Email-authentication alignment + normalized DMARC policy for a domain.

        Composes the vendored DMARC normalizer's ``AlignmentChecker``. The DNS
        ``resolver`` is an injected seam (any object with
        ``resolve(name, rdtype) -> list[str]``); with ``None`` (the default) the
        check runs offline and reports "not aligned" — fail-closed, so a missing
        resolver never falsely asserts a domain is authenticated.

        Returns an ``AuthAlignmentResult`` (``.fully_aligned``, ``.dmarc_policy``).
        Imported lazily so the engine's core import stays dependency-free even if
        a fork strips the normalizer.
        """
        from ._vendor.dmarc_normalizer import AlignmentChecker

        return AlignmentChecker(resolver=resolver).check_alignment(sending_domain)

    # ── optional step (d-ii): variant selection ───────────────────
    def select_variant(
        self,
        arms_state: Mapping[str, Mapping[str, int]],
        *,
        strategy_id: str = "thompson_sampling",
        **strategy_kwargs: Any,
    ) -> str:
        """Choose a message variant via a multi-armed bandit strategy.

        ``arms_state`` is the generic ``{arm_id: {"successes": int,
        "failures": int}}`` mapping. ``strategy_id`` is one of
        ``"thompson_sampling"`` / ``"epsilon_greedy"`` / ``"ucb1"`` /
        ``"random_baseline"``; pass ``rng=random.Random(seed)`` for reproducible
        selection in tests. Imported lazily so the engine's core import stays
        dependency-free even if a fork strips the bandit strategies.
        """
        from ._vendor.bandit_strategies import resolve_strategy

        strat = resolve_strategy(strategy_id, **strategy_kwargs)
        return strat.allocate({k: dict(v) for k, v in arms_state.items()})

    # ── the introspection surface: which invariants are armed ─────
    def authorize(self, *, verbatim_response: Optional[str], responsible_owner: Optional[str]) -> bool:
        """Prove a human sign-off envelope is substantive enough to authorize.

        Returns ``True`` if the envelope clears the never-auto-act guard; raises
        :class:`SignoffRequired` otherwise. This *enforces* the guard (it
        constructs the gated record), it does not re-implement it — so callers
        that want a "collect a real sign-off before flipping the opt-in" step get
        the same substance floor the rest of the platform uses.
        """
        _SideEffectAuthorization(
            status="authorized",
            verbatim_response=verbatim_response,
            responsible_owner=responsible_owner,
        )
        return True

    def moat_status(self) -> Dict[str, Any]:
        """Report which substrate-safety invariants are armed.

        A read-only introspection surface so an operator can answer "is this
        engine safe right now?" without reading code. Each invariant reports
        ``armed`` plus a short ``detail``:

        - ``test_mode_default_safe`` — the test-mode gate. ``armed`` is ``True``
          whenever the gate is NOT open, i.e. real dispatch is *not* enabled.
          The only way to disarm it is the explicit literal opt-in.
        - ``fail_closed_preflight`` — the generic gate set is wired and the
          do-not-contact gate defers when unconfigured (always structurally
          armed here).
        - ``jurisdiction_acknowledgement`` — the consent-gated activation
          invariant from the visitor models is available (proved live below).
        - ``never_auto_act`` — the sign-off guard is wired (proved live below).
        """
        test_mode = self._test_mode_predicate()
        return {
            "test_mode_default_safe": {
                "armed": test_mode,
                "detail": (
                    "real dispatch is suppressed; set "
                    f"{TEST_MODE_ENV_VAR}='false' (literal) to open the gate"
                    if test_mode
                    else f"OPEN — {TEST_MODE_ENV_VAR}='false' is set; real dispatch is enabled"
                ),
            },
            "fail_closed_preflight": {
                "armed": True,
                "detail": (
                    "seven generic gates wired; the do-not-contact gate defers "
                    "when its check is unconfigured (never passes by default)"
                ),
            },
            "jurisdiction_acknowledgement": {
                "armed": self._jurisdiction_gate_armed(),
                "detail": (
                    "activating a visitor-identification provider requires an "
                    "explicit jurisdiction acknowledgement (GDPR/CCPA/PECR/LGPD)"
                ),
            },
            "never_auto_act": {
                "armed": self._never_auto_act_armed(),
                "detail": (
                    "a record cannot enter a consequential status without a "
                    "substantive human verbatim sign-off + responsible owner"
                ),
            },
        }

    @staticmethod
    def _jurisdiction_gate_armed() -> bool:
        """Prove the consent-gated activation invariant fires (does not just exist)."""
        try:
            VisitorProviderConfig(
                provider_id="probe",
                tenant_id="probe",
                provider_kind="example_pixel",
                auth_method="pixel_only",
                is_active=True,  # activation WITHOUT acknowledgement must raise
            )
        except JurisdictionAcknowledgementRequired:
            return True
        return False

    @staticmethod
    def _never_auto_act_armed() -> bool:
        """Prove the sign-off guard fires on an unsigned consequential record."""
        try:
            _SideEffectAuthorization(status="authorized")  # no verbatim/owner
        except SignoffRequired:
            return True
        return False
