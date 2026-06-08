"""Composition tests for SafeActionEngine.

Every test here exercises the spine in-process with pure standard library + small
fakes — no network, no third-party deps — so the gate logic, the fail-closed
defaults, the test-mode discipline, and the typed-suppression invariant all run on
bare Python 3.9. (A ``requests``-backed transport is out of scope for the engine
itself; the engine's only seams are plain callables/objects.)
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

import safe_action_engine as s


# ── small fakes ─────────────────────────────────────────────────


class _FakeProvider(s.Provider):
    """A real (opt-in) provider that 'sends' without any network IO."""

    provider_id = "fake"
    channel = "email"

    def send(self, message: s.Message) -> s.Result:
        return s.Result(
            channel=self.channel,
            provider_id=self.provider_id,
            recipient=message.recipient,
            status="sent",
            provider_message_id="fake-msg-1",
        )

    def health_check(self):
        return {"provider_id": "fake", "available": True}


def _msg(recipient: str = "user@example.com") -> s.Message:
    return s.Message(recipient=recipient, body="<p>hi</p>", subject="Hi", metadata={"corr": "c1"})


def _open_engine() -> s.SafeActionEngine:
    """An engine whose test-mode gate is OPEN and has a real fake provider wired."""
    reg = s.ProviderRegistry(test_mode_predicate=lambda: False)
    reg.register("email", "fake", _FakeProvider)
    return s.SafeActionEngine(registry=reg, test_mode_predicate=lambda: False)


# ── 1. A send in test mode is suppressed with a TYPED event (never dropped) ──


def test_test_mode_default_safe_suppresses_with_typed_event():
    eng = s.SafeActionEngine()  # default: test mode (no env opt-in)
    r = eng.send("email", _msg())
    assert r.outcome == s.OUTCOME_SUPPRESSED
    assert r.reached_world is False
    # The suppression is a TYPED, auditable record — not None, not an exception.
    assert isinstance(r.suppressed, s.SuppressionEvent)
    assert r.suppressed.stage == "test_mode"
    assert r.suppressed.reason_code == s.TEST_MODE_BLOCKED_CODE
    assert r.result is None
    # Frozen + serialisable for an audit log.
    d = r.suppressed.to_dict()
    assert d["reason_code"] == s.TEST_MODE_BLOCKED_CODE
    assert d["metadata"] == {"corr": "c1"}


def test_suppression_event_is_frozen():
    eng = s.SafeActionEngine()
    ev = eng.send("email", _msg()).suppressed
    with pytest.raises(Exception):
        ev.reason = "tampered"  # frozen dataclass → no in-place mutation


def test_only_literal_false_opens_the_gate():
    # The default-safe predicate: every value except literal lowercase "false"
    # keeps the gate closed.
    assert s.is_test_mode_active.__call__  # callable
    for env_value, expected_test_mode in [
        (None, True),
        ("true", True),
        ("True", True),
        ("FALSE", True),
        ("1", True),
        ("", True),
        ("false", False),
    ]:
        import os

        var = s.TEST_MODE_ENV_VAR
        prev = os.environ.get(var)
        try:
            if env_value is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = env_value
            assert s.is_test_mode_active() is expected_test_mode, env_value
        finally:
            if prev is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = prev


# ── 2. A failing preflight defers/blocks the action (nothing dispatched) ──


def test_failing_generic_preflight_blocks_before_any_provider():
    # An engine whose gate is OPEN — so if preflight did NOT short-circuit, this
    # would dispatch. The missing legal footer must block it first.
    eng = _open_engine()
    r = eng.send(
        "email",
        _msg(),
        provider_id="fake",
        preflight_action={
            "sender_address": "from@example.com",
            "recipient_address": "user@example.com",
            "body": "no footer here",  # missing unsubscribe + address → block
        },
    )
    assert r.outcome == s.OUTCOME_SUPPRESSED
    assert r.suppressed.stage == "preflight"
    assert r.suppressed.disposition == s.DISPOSITION_BLOCK
    assert r.result is None


def test_send_window_outside_window_defers():
    eng = _open_engine()
    eng.policy = eng.policy  # noqa  (policy is set in ctor; this is illustrative)
    eng = s.SafeActionEngine(
        registry=s.ProviderRegistry(test_mode_predicate=lambda: False),
        test_mode_predicate=lambda: False,
        policy=s.PreflightPolicy(
            timezone_name="UTC",
            send_window_start_hour=9,
            send_window_end_hour=10,
            legal_name="Acme, Inc.",
        ),
    )
    night = datetime(2026, 1, 1, 3, 0, tzinfo=timezone.utc)  # 03:00 UTC, outside 9–10
    r = eng.send(
        "email",
        _msg(),
        preflight_action={
            "sender_address": "from@example.com",
            "recipient_address": "user@example.com",
            "body": "Reach out — from Acme, Inc.",  # legal_name present → footer passes
        },
        now=night,
    )
    assert r.outcome == s.OUTCOME_SUPPRESSED
    assert r.suppressed.stage == "preflight"
    assert r.suppressed.disposition == s.DISPOSITION_DEFER  # send-window → retry later
    assert r.suppressed.reason_code == "send_window"


# ── per-channel statutory gate defers, before the provider is touched ──


def test_sms_quiet_hours_defers_at_channel_gate():
    eng = s.SafeActionEngine()  # even in test mode, the channel gate runs first
    r = eng.send(
        "sms",
        s.Message(recipient="+15551234567", body="hi"),
        channel_gate_kwargs={
            "recipient_timezone": "America/New_York",
            "recipient_local_now": datetime(2026, 1, 1, 23, 0),  # 23:00 local → quiet hours
        },
    )
    assert r.outcome == s.OUTCOME_SUPPRESSED
    assert r.suppressed.stage == "channel_gate"
    assert r.suppressed.disposition == s.DISPOSITION_DEFER
    assert r.suppressed.reason_code == "sms_quiet_hours_violation"


def test_sms_invalid_timezone_fails_closed():
    eng = s.SafeActionEngine()
    r = eng.send(
        "sms",
        s.Message(recipient="+15551234567", body="hi"),
        channel_gate_kwargs={"recipient_timezone": ""},  # missing tz → cannot prove safe
    )
    assert r.outcome == s.OUTCOME_SUPPRESSED
    assert r.suppressed.stage == "channel_gate"
    assert r.suppressed.reason_code == "sms_invalid_timezone"


def test_whatsapp_outside_window_defers_without_template():
    eng = s.SafeActionEngine()
    r = eng.send(
        "whatsapp",
        s.Message(recipient="+15551234567", body="hi"),
        channel_gate_kwargs={"last_inbound_at": None},  # no inbound → must use template
    )
    assert r.outcome == s.OUTCOME_SUPPRESSED
    assert r.suppressed.stage == "channel_gate"
    assert r.suppressed.reason_code == "whatsapp_no_inbound"


# ── 3. A real dispatch reaches the world only after the gate is open ──


def test_real_dispatch_requires_open_gate_and_passing_gates():
    eng = _open_engine()
    r = eng.send("email", _msg(), provider_id="fake")
    assert r.outcome == s.OUTCOME_DISPATCHED
    assert r.reached_world is True
    assert r.result is not None
    assert r.result.status == "sent"
    assert r.result.provider_message_id == "fake-msg-1"
    assert r.suppressed is None


def test_dry_run_provider_records_not_dispatches():
    # Gate open, but the wired provider is the unbranded TransportProvider with no
    # transport → it RECORDS the intended send (dry-run), it does not reach the world.
    reg = s.ProviderRegistry(test_mode_predicate=lambda: False)
    reg.register("email", "dryrun", lambda: s.TransportProvider("dryrun", "email", transport=None))
    eng = s.SafeActionEngine(registry=reg, test_mode_predicate=lambda: False)
    r = eng.send("email", _msg(), provider_id="dryrun")
    assert r.outcome == s.OUTCOME_RECORDED
    assert r.reached_world is False
    assert r.result is not None
    assert r.result.status == "queued"
    assert r.result.reason_code == "DRY_RUN_NO_TRANSPORT"


def test_open_gate_still_blocks_a_failing_channel_gate():
    # Opening the test-mode gate must NOT bypass the statutory channel gate.
    reg = s.ProviderRegistry(test_mode_predicate=lambda: False)
    reg.register("sms", "fake", lambda: _FakeProvider())
    eng = s.SafeActionEngine(registry=reg, test_mode_predicate=lambda: False)
    r = eng.send(
        "sms",
        s.Message(recipient="+15551234567", body="hi"),
        provider_id="fake",
        channel_gate_kwargs={
            "recipient_timezone": "America/New_York",
            "recipient_local_now": datetime(2026, 1, 1, 23, 0),  # quiet hours
        },
    )
    assert r.outcome == s.OUTCOME_SUPPRESSED
    assert r.suppressed.stage == "channel_gate"


# ── 4. The moat-status surface reports the invariants armed ──


def test_moat_status_reports_all_invariants_armed_by_default():
    eng = s.SafeActionEngine()  # default: test mode on
    ms = eng.moat_status()
    assert set(ms) == {
        "test_mode_default_safe",
        "fail_closed_preflight",
        "jurisdiction_acknowledgement",
        "never_auto_act",
    }
    for key in ms:
        assert ms[key]["armed"] is True, key
        assert ms[key]["detail"]


def test_moat_status_reflects_open_gate():
    eng = s.SafeActionEngine(test_mode_predicate=lambda: False)
    ms = eng.moat_status()
    # When the opt-in is set, the test-mode invariant is DISARMED (real dispatch
    # enabled) — the report does not lie about the posture.
    assert ms["test_mode_default_safe"]["armed"] is False
    # The other invariants remain structurally armed.
    assert ms["fail_closed_preflight"]["armed"] is True
    assert ms["jurisdiction_acknowledgement"]["armed"] is True
    assert ms["never_auto_act"]["armed"] is True


def test_jurisdiction_and_never_auto_act_are_proved_live_not_asserted():
    # The moat-status probes actually construct the gated records and confirm they
    # raise — so a regression that loosened either guard would flip 'armed' to False.
    eng = s.SafeActionEngine()
    assert eng._jurisdiction_gate_armed() is True
    assert eng._never_auto_act_armed() is True


# ── the authorize() sign-off enforcement surface ──


def test_authorize_requires_substantive_signoff():
    eng = s.SafeActionEngine()
    # A substantive verbatim + owner clears the guard.
    assert eng.authorize(
        verbatim_response=(
            "Authorized after reviewing the recipient list, the send window, and "
            "confirming the opt-out footer with compliance."
        ),
        responsible_owner="Release Manager",
    ) is True


def test_authorize_rejects_missing_or_trivial_signoff():
    eng = s.SafeActionEngine()
    with pytest.raises(s.SignoffRequired):
        eng.authorize(verbatim_response=None, responsible_owner=None)
    with pytest.raises(s.SignoffRequired):
        eng.authorize(verbatim_response="ok", responsible_owner="Someone")  # too short


# ── optional steps: deliverability + variant selection ──


def test_deliverability_offline_is_fail_closed():
    eng = s.SafeActionEngine()
    align = eng.check_deliverability("example.com")  # no resolver injected
    assert align.fully_aligned is False
    assert align.spf_aligned is False
    assert align.dmarc_aligned is False
    assert align.dmarc_policy == "unknown"


def test_deliverability_with_injected_resolver_normalizes_policy():
    class _FakeResolver:
        def resolve(self, name, rdtype="TXT"):
            if name == "example.com":
                return ["v=spf1 include:_spf.example.com ~all"]
            if name == "_dmarc.example.com":
                return ["v=DMARC1; p=reject; rua=mailto:r@example.com"]
            return []

    eng = s.SafeActionEngine()
    align = eng.check_deliverability("example.com", resolver=_FakeResolver())
    assert align.spf_aligned is True
    assert align.dmarc_aligned is True
    assert align.dmarc_policy == "reject"


def test_variant_selection_is_deterministic_with_seed():
    import random

    eng = s.SafeActionEngine()
    arms = {"a": {"successes": 40, "failures": 1}, "b": {"successes": 1, "failures": 40}}
    # UCB1 is deterministic; the clearly-better arm "a" is chosen.
    assert eng.select_variant(arms, strategy_id="ucb1") == "a"
    # Thompson sampling with a fixed rng is reproducible.
    chosen = eng.select_variant(arms, strategy_id="thompson_sampling", rng=random.Random(7))
    assert chosen in arms


def test_unknown_channel_without_per_channel_gate_raises_on_channel_gate():
    eng = s.SafeActionEngine()
    with pytest.raises(ValueError):
        eng.channel_gate("email", "user@example.com")  # email has no per-channel gate
