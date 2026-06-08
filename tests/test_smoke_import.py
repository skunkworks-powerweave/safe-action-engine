"""Smoke test: the spine and every vendored primitive import cleanly.

Pure stdlib — runs on bare Python 3.9 with no third-party dependencies.
"""


def test_package_imports():
    import safe_action_engine  # noqa: F401

    assert safe_action_engine.__version__ == "1.0.0"


def test_public_symbols_present():
    import safe_action_engine as s

    for name in (
        "SafeActionEngine",
        "SafeActionResult",
        "SuppressionEvent",
        "Message",
        "ProviderRegistry",
        "PreflightPolicy",
        "ChannelCadenceState",
        "SignoffRequired",
        "PER_CHANNEL_GATES",
        "OUTCOME_DISPATCHED",
        "OUTCOME_RECORDED",
        "OUTCOME_SUPPRESSED",
    ):
        assert hasattr(s, name), f"missing public symbol: {name}"
        assert name in s.__all__


def test_vendored_primitives_importable():
    # Every vendored package must import as a subpackage of the spine, so a fork
    # is self-contained with no private index.
    from safe_action_engine._vendor import (  # noqa: F401
        bandit_strategies,
        byoi_provider_kit,
        dmarc_normalizer,
        gdpr_safe_visitor_models,
        multichannel_preflight,
        never_auto_act_guard,
        outbound_preflight_gates,
        safe_transactional_mailer,
    )
