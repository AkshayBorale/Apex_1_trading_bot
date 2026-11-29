# v1.0.1 verification results

> **Latest exact-code-commit CI snapshot.** Run #126 validated source commit `8ca2b4cb3be4069a1067dfe03f96d996a1026751`. Subsequent branch changes update documentation only; no runtime or test code changed after this verified commit.

## Offline verification

- Workflow: [APEX-1M offline verification and release candidate — run #126](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46266726069)
- Tested source commit: `8ca2b4cb3be4069a1067dfe03f96d996a1026751`
- Application suite: **740 passed**
- Evidence-interface v1.0.1 suite: **163 passed**
- Targeted mutation probes: **21/21 detected**
- Application static audit: **PASS** (80 app modules parsed; offline boundary and migration call graph clean)
- Evidence-interface offline boundary audit: **PASS** (0 findings)
- Python compilation: **PASS**
- Artifact ID: `15312621795`
- Artifact name: `apex-offline-verification-d434a6902a874e00a8a9f952fe90a2b3c52560e1`
- Artifact SHA-256: `f3a4af42d9cc8792312a94c7d13e435f44df77a3af1c29193c04cda7b80d1997`

The artifact contains the application JUnit report, evidence-interface JUnit report, and per-probe mutation JSON. GitHub Actions retains it for 30 days.

## F-7 status — public API mitigation implemented; deployment acceptance pending

- Public `validate_evidence()` and `validate_and_consume_evidence()` no longer accept caller-supplied `now` or a clock provider.
- One immutable clock sample flows through freshness, sequence, validation-result metadata, and replay persistence.
- Recovery-permit expiry checks use the installed trusted authority; the recovery context no longer carries caller-supplied validation time.
- `ChronyNTSClock` requires an explicit source allowlist, NTS authentication state, bounded uncertainty, and wall/monotonic consistency.
- Missing/unhealthy clock authority returns `CLOCK_UNTRUSTED` before replay-state reads or mutations.
- Clock-failure tests assert unchanged ledger digest, checkpoint bytes, and external anchor.
- **Not yet deployment-accepted:** the actual Oracle VPS Chrony/NTS configuration, approved source allowlist, loopback `authdata` access, and trusted service bootstrap call have not been verified. Independent Claude security review is pending.

See `F7_TRUSTED_CLOCK_DESIGN.md` and `CHRONY_NTS_DEPLOYMENT_REQUIREMENTS.md`.

## Scope and acceptance

All results are synthetic/offline verification only. No VPS, systemd service, broker, MT5, XM, or live execution was used or changed. SHADOW_SIM-only restrictions remain unchanged. G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED.

