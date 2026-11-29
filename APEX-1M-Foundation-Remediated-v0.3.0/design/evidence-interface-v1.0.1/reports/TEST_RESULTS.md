# v1.0.1 verification results

> **Current exact-commit CI snapshot.** This report describes the code at source commit `4914f718eee4e92d51217072e31fe87669cfb766`. The verification run is linked below. Any subsequent source-code change requires a new exact-commit run.

## Latest offline verification

- Workflow: [APEX-1M offline verification and release candidate](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46264005746)
- Source commit: `4914f718eee4e92d51217072e31fe87669cfb766`
- Application suite: **740 passed**
- Evidence-interface v1.0.1 suite: **138 passed**
- Mutation probes: **21/21 detected**, classified from JUnit XML with healthy named baselines
- Application static audit: **PASS** (80 modules parsed)
- Evidence-interface offline boundary audit: **PASS** (0 findings)
- Python compilation: **PASS**
- Offline verification artifact: `apex-offline-verification-2b61c34642d6c8a4a53dc2b08ad9dc9e91f48a48`
- Artifact ID: `15310479492`
- Artifact SHA-256: `a96b064fe63954528e47622f80d99235d2954fb32678284d8a86d790c4a5bd73`

The artifact contains the application JUnit report, evidence-interface JUnit report, and per-probe mutation JSON. It is retained by GitHub Actions for 30 days.

## Known limitation — F-7

The future-clock poisoning scenario is now reproduced by a dedicated test. The test intentionally demonstrates the vulnerability: a caller-supplied 2099 clock can poison the validation watermark and cause later legitimate evidence to be rejected. **This is not a mitigation.** The interface remains synthetic/offline-only. A trusted injected clock with bounded skew and discontinuity handling is required before any Phase 2.3 integration.

## Scope and acceptance

All results above are synthetic/offline verification only. No broker, MT5, XM, VPS or live execution was used. SHADOW_SIM-only restrictions remain unchanged. G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED.

## Historical snapshots

Earlier local and v1.0.0 test counts are retained only as historical provenance. They are not current v1.0.1 acceptance evidence. See `INDEPENDENT_VERIFICATION.md` for the historical v1.0.0 record.
