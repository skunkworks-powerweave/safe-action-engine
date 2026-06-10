# safe-action-engine

**Nothing reaches the outside world by accident — and what's blocked is recorded, not dropped.**

Wiring an integration that *can* send a message is easy. Operating a system that sends to real people — under statutory windows, without leaking to a recipient who opted out, never by accident from a misconfigured environment, and with an auditable trail of everything it *didn't* send — is the part teams rebuild over and over, late and inconsistently. This package is that part, as one composition chokepoint.

`SafeActionEngine.send(...)` puts every consequential **external** side-effect (send / dispatch / publish) through gates, in order:

1. **Generic preflight** — the seven fail-closed gates (address format, legal footer, send window, do-not-contact, recipient issue, cadence, idempotency). A gate that cannot *prove* the action is safe blocks or defers — it never passes by default.
2. **Per-channel statutory gate** — for `linkedin` / `whatsapp` / `sms` / `social`, the matching gate (LinkedIn cadence, WhatsApp 24h customer-care window, SMS quiet hours, social daily cap). `email` has none and proceeds on the generic gates.
3. **Test-mode-first provider resolution** — the provider is resolved through a default-safe registry. Every environment value except the literal lowercase `"false"` keeps real dispatch off. Reaching the outside world requires an explicit, unambiguous opt-in.
4. **Typed suppression** — a blocked/deferred attempt comes back as a **`SuppressionEvent`** (an auditable record carrying a disposition + reason code), never a silent `None` and never a raised exception.

Two optional steps round it out: a **deliverability check** (SPF/DKIM/DMARC alignment + normalized DMARC policy) and **variant selection** via a multi-armed bandit. And `moat_status()` introspects which substrate-safety invariants are armed.

## The moat

Most outbound stacks give you step 0 (call a provider) and leave the gates, the safe default, and the audit trail to be bolted on per-feature. Here they are **structural and inline on the hot path**: a side-effect cannot skip the gates, because the gates *are* the send. The default is *don't send*, and disarming it takes one explicit literal opt-in — so a typo, an unset variable, or an unexpected config value can never flip the system into sending. Every block is a typed, recorded event you can route and audit. Fork this and your product inherits fail-closed outbound, test-mode-by-default delivery, and a regulator-ready suppression trail on day one. See [docs/MOAT.md](docs/MOAT.md).

## Install

```bash
pip install -e .            # the engine itself needs zero third-party deps (Python 3.9+)
pip install -e ".[http]"    # optional: a requests-backed transport adapter
pip install -e ".[dns]"     # optional: a dnspython-backed resolver for the deliverability check
```

## Quickstart

```python
from datetime import datetime
from safe_action_engine import Message, ProviderRegistry, SafeActionEngine

eng = SafeActionEngine()                       # default: TEST MODE — nothing sends

# 1. In test mode a send is SUPPRESSED with a typed event (not dropped):
r = eng.send("email", Message(recipient="real.person@company.example", body="<p>Hi</p>"))
assert r.outcome == "suppressed" and r.suppressed.reason_code == "TEST_MODE_BLOCKED"

# 2. A per-channel statutory gate DEFERS before any provider is touched:
r = eng.send("sms", Message(recipient="+15551234567", body="hi"),
             channel_gate_kwargs={"recipient_timezone": "America/New_York",
                                  "recipient_local_now": datetime(2026, 1, 1, 23, 0)})
assert r.suppressed.stage == "channel_gate"   # 23:00 local → TCPA quiet hours

# 3. Only the explicit literal opt-in opens the gate to a real provider:
reg = ProviderRegistry(test_mode_predicate=lambda: False)   # gate OPEN
reg.register("email", "my_provider", MyProviderFactory)     # your adapter
eng_live = SafeActionEngine(registry=reg, test_mode_predicate=lambda: False)
```

A full runnable demo (test-mode suppression, the channel-gate defer, a real dispatch, the deliverability check, the bandit pick, and the moat-status surface) is in [examples/minimal/quickstart.py](examples/minimal/quickstart.py).

## What's inside

This is a **composition spine** — it vendors eight standalone MIT primitives (under `src/safe_action_engine/_vendor/`, see [VENDORED.md](src/safe_action_engine/_vendor/VENDORED.md)) and wires them: `outbound-preflight-gates` + `multichannel-preflight` (the gates), `byoi-provider-kit` (the test-mode-default-safe resolution + the typed `blocked` result), `safe-transactional-mailer` (the default-safe dispatcher pattern), `dmarc-policy-normalizer` (the deliverability check), `multi-armed-bandit-strategies` (variant selection), and `gdpr-safe-visitor-models` + `never-auto-act-guard` (the consent + sign-off invariants surfaced in `moat_status`). Each is independently forkable; this repo is the working assembly.

**Domain-neutral by construction.** The vocabulary is *outbound action / recipient / message* and generic comms channels (`email` / `linkedin` / `whatsapp` / `sms` / `social`). Vendors are not named — providers are an abstraction with an unbranded example adapter. The legal-footer text, send window, cadence gaps, quiet-hour bounds, and per-platform caps are all caller-supplied. Statutory concepts (TCPA quiet hours, the WhatsApp 24h window, DMARC) are generic facts, not a business domain.

## License

MIT — see [LICENSE](LICENSE).

<!-- POWERWEAVE-SEO:START -->

---

## About Powerweave Skunkworks

**Powerweave Skunkworks** is the **AI R&D division** of [Powerweave Software Services](https://powerweave.com) — a rapid-innovation lab that turns real-world product feedback into working, reusable, open-source building blocks. Working in parallel to the main engineering backlog, a lean, cross-functional team of product and technology specialists (UX, data, software engineering, and AI) fast-tracks high-priority ideas into validated modules ready for full-scale build-out.

**`safe-action-engine`** is one such building block — a **de-domained, MIT-licensed, dependency-light** component extracted from Powerweave's internal R&D and engineered to be forked into any SaaS or enterprise product.

- 🧪 **Powerweave Skunkworks on GitHub** — https://github.com/skunkworks-powerweave
- 🌐 **Powerweave** — https://powerweave.com
- 💼 **Powerweave on LinkedIn** — https://www.linkedin.com/company/powerweave

## About Powerweave

[Powerweave Software Services Pvt. Ltd.](https://powerweave.com) is a digital-transformation company founded in 2001 and headquartered in Mumbai, India. With **25+ years of experience**, **1,700+ professionals**, and **350+ global customers**, Powerweave builds platforms, processes, and teams across **enterprise eCommerce, AI-powered procurement, Microsoft Dynamics ERP, business services, and sustainability** — with a strong focus on **cutting-edge AI automation** that streamlines workflows, reduces manual errors, and accelerates decision-making. Powerweave is **ISO 27001:2013** certified.

**Explore Powerweave**
- 🌐 Website — https://powerweave.com
- 💼 LinkedIn — https://www.linkedin.com/company/powerweave
- 𝕏 Twitter / X — https://twitter.com/powerweave
- ▶️ YouTube — https://www.youtube.com/channel/UCE1t_rg38z4n5BAg29PDZFA
- 📘 Facebook — https://www.facebook.com/PowerweaveSoftwareSolutions/
- 🛒 Enterprise eCommerce — https://www.powerweave.com/solutions/enterprise-ecommerce/
- 📦 AI-Powered Procurement — https://www.powerweave.com/solutions/procurement/
- 🧮 Microsoft Dynamics ERP — https://www.powerweave.com/solutions/microsoft-dynamics-erp/
- 🌱 Snowkap — Sustainability — https://www.snowkap.com/
- 🎨 Powerweave Studio — https://www.powerweavestudio.com/
- 🧑‍💼 About Us & Leadership — https://www.powerweave.com/about-us/
- 🚀 Careers — https://www.powerweave.com/careers/

## Maintainers — Powerweave Skunkworks

- [Rajesh Patel](https://www.linkedin.com/in/rajesh-patel-7ba1164/)
- [Tarun Bhasin](https://www.linkedin.com/in/tarun-bhasin/)
- [Ayadi Mishra](https://www.linkedin.com/in/ayadimishra-climate-adaptation-and-ecosystem-restoration/)
- [Rahil Naik](https://www.linkedin.com/in/rahil-naik-b32244349/)

---
<sub><b>Keywords:</b> outbound · compliance · fail-closed · test-mode · guardrails · preflight · suppression · safety · audit · Powerweave · Powerweave Skunkworks · AI R&D · open source · MIT · Python · forkable.</sub>

<!-- POWERWEAVE-SEO:END -->
