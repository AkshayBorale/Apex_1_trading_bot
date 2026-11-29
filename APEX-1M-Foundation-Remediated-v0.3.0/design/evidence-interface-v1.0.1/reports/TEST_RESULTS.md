# v1.0.1 verification results

> **Latest completed offline CI snapshot.** The run below validated source commit `c674158574019ec616d5f46a55fdddee5408a334`. Subsequent branch commits add only documentation/checkpoint material; no runtime or test code changed after this tested commit.

## Latest offline verification

- Workflow: [APEX-1M offline verification and release candidate — run #86](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46264770148)
- Tested source commit: `c674158574019ec616d5f46a55fdddee5408a334`
- Application suite: **740 passed**
- Evidence-interface v1.0.1 suite: **138 passed**
- Mutation probes: **21/21 detected**, classified from JUnit XML with healthy named baselines
- Application static audit: **PASS**
- Evidence-interface offline boundary audit: **PASS**
- Python compilation: **PASS**
- Offline verification artifact ID: `15311811062`
- Artifact SHA-256: `e72290dff679cd1f5cc0ba0855b1364bf93d70641a74ec3b094b8f1868d933ad`

The artifact contains the application JUnit report, evidence-interface JUnit report, and per-probe mutation JSON. It is retained by GitHub Actions for 30 days.

## Known limitation — F-7

The future-clock poisoning scenario is reproduced by a dedicated test. The test intentionally demonstrates the vulnerability: a caller-supplied 2099 clock can poison the validation watermark and cause later legitimate evidence to be rejected. **This is not a mitigation.**

A design-only specification is now recorded in `F7_TRUSTED_CLOCK_DESIGN.md`. It defines the required host-adapter trust boundary, coherent immutable clock sample, bounded uncertainty/skew, monotonic discontinuity handling, restart semantics and adversarial test matrix. No trusted-time provider currently exists in this repository, and no F-7 runtime mitigation has been implemented. Do not treat the design note as implementation evidence.

## Scope and acceptance

All results above are synthetic/offline verification only. No broker, MT5, XM, VPS or live execution was used. SHADOW_SIM-only restrictions remain unchanged. G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED.

## Historical snapshots

Earlier local and v1.0.0 test counts are retained only as historical provenance. They are not current v1.0.1 acceptance evidence. See `INDEPENDENT_VERIFICATION.md` for the historical v1.0.0 record.
