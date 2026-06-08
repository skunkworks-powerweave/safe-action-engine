"""Minimal, runnable demo of the safe-action chokepoint — in-process, no network.

    python examples/minimal/quickstart.py

Shows, end-to-end:
  1. a send in the default-safe TEST MODE is suppressed with a TYPED event
     (recorded, not silently dropped);
  2. a failing per-channel statutory gate (SMS quiet hours) defers before any
     provider is touched;
  3. opening the explicit literal opt-in lets a real (here, fake) provider
     dispatch — and the same action still clears its gates first;
  4. an optional deliverability check (offline → fail-closed) and a variant
     pick via a multi-armed bandit;
  5. the moat-status surface reporting which invariants are armed.
"""
from datetime import datetime

from safe_action_engine import (
    Message,
    Provider,
    ProviderRegistry,
    Result,
    SafeActionEngine,
)


class FakeProvider(Provider):
    """A real, opt-in provider that 'sends' without any network IO."""

    provider_id = "fake"
    channel = "email"

    def send(self, message: Message) -> Result:
        return Result(
            channel="email",
            provider_id="fake",
            recipient=message.recipient,
            status="sent",
            provider_message_id="fake-msg-1",
        )

    def health_check(self):
        return {"provider_id": "fake", "available": True}


def main() -> None:
    msg = Message(recipient="real.person@company.example", body="<p>Hi</p>", subject="Hi")

    # ── 1. Default-safe: test mode → suppressed with a TYPED event ──
    eng = SafeActionEngine()  # no opt-in → test mode
    r1 = eng.send("email", msg)
    print(
        f"1. email (test mode)   -> {r1.outcome:11} | reached world? {r1.reached_world} "
        f"| typed suppression: {r1.suppressed.reason_code}"
    )

    # ── 2. Per-channel statutory gate defers before any provider ──
    r2 = eng.send(
        "sms",
        Message(recipient="+15551234567", body="hi"),
        channel_gate_kwargs={
            "recipient_timezone": "America/New_York",
            "recipient_local_now": datetime(2026, 1, 1, 23, 0),  # 23:00 → quiet hours
        },
    )
    print(
        f"2. sms (quiet hours)   -> {r2.outcome:11} | stage={r2.suppressed.stage} "
        f"disposition={r2.suppressed.disposition} ({r2.suppressed.reason_code})"
    )

    # ── 3. Explicit opt-in + a real provider → dispatched ──
    reg = ProviderRegistry(test_mode_predicate=lambda: False)  # gate OPEN
    reg.register("email", "fake", FakeProvider)
    eng_open = SafeActionEngine(registry=reg, test_mode_predicate=lambda: False)
    r3 = eng_open.send("email", msg, provider_id="fake")
    print(
        f"3. email (opt-in real) -> {r3.outcome:11} | reached world? {r3.reached_world} "
        f"| provider_message_id={r3.result.provider_message_id}"
    )

    # ── 4. Optional: deliverability (offline → fail-closed) + variant pick ──
    align = eng.check_deliverability("example.com")  # no resolver → not aligned
    variant = eng.select_variant(
        {"a": {"successes": 40, "failures": 1}, "b": {"successes": 1, "failures": 40}},
        strategy_id="ucb1",
    )
    print(
        f"4. deliverability      -> fully_aligned={align.fully_aligned} "
        f"dmarc_policy={align.dmarc_policy!r} | bandit chose variant {variant!r}"
    )

    # ── 5. The moat-status introspection surface ──
    print("5. moat-status         ->")
    for name, info in eng.moat_status().items():
        print(f"      {'ARMED' if info['armed'] else 'open ':5}  {name}")


if __name__ == "__main__":
    main()
