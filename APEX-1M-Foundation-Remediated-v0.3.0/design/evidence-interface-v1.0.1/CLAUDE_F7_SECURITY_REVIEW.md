# Claude Independent Security Review — F-7 Trusted Clock

**Review mode:** independent audit only. Do not edit files, push commits, or merge PRs. Review the exact code diff and report findings.

## Repository and scope

- Repository: `AkshayBorale/Apex_1_trading_bot`
- F-7 branch: `remediation/f7-trusted-clock-boundary`
- F-7 PR: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/3
- Base remediation PR: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/1
- Code commit validated by CI: `8ca2b4cb3be4069a1067dfe03f96d996a1026751`
- Current branch head contains documentation-only updates after that code commit.
- Exact-code CI: run #126, https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46266726069
- Latest branch-head CI: run #137, https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46267155701 — success on documentation/checkpoint head `72525e36e956f36fe68b76c98f9ca8b14786b343`.
- Latest branch-head artifact ID: `15312443670`; SHA-256: `fabbad17f90b8c8bd7a34fb57230564f24ff86e25f2485fa511fc6229ae7d28d`.
- Evidence: 740 application tests, 163 evidence-interface tests, 21/21 mutation probes, compilation and both static audits passed.
- Artifact ID: `15312621795`; SHA-256: `f3a4af42d9cc8792312a94c7d13e435f44df77a3af1c29193c04cda7b80d1997`.

## Code areas to inspect

Primary implementation:
- `evidence_interface/clock.py`
- `evidence_interface/bootstrap.py`
- `evidence_interface/validation.py`
- `evidence_interface/recovery.py`
- `evidence_interface/models.py`
- `evidence_interface/enums.py`
- `evidence_interface/failures.py`

Tests and support:
- `tests/test_trusted_clock.py`
- `tests/test_f7_trusted_clock_integration.py`
- `tests/replay_v101/test_unchanged_snapshots.py`
- `tests/recovery/test_recovery_state_machine.py`
- `tests/support.py`
- `tests/conftest.py`

Deployment assumptions:
- `CHRONY_NTS_DEPLOYMENT_REQUIREMENTS.md`
- `F7_TRUSTED_CLOCK_DESIGN.md`
- `SECURITY_LIMITATIONS.md`

## Intended threat model

- Evidence/API callers are untrusted and must not supply validation or recovery time.
- Python code executing inside the validator process, the host bootstrap, and its dependencies are trusted. Python private names are not a security boundary.
- The host time source candidate is Chrony using NTS on the recorded Ubuntu 26.04 target.
- The actual Oracle VPS configuration, active NTS source list, loopback command permissions, and service bootstrap integration have NOT been inspected or changed.
- The package remains synthetic/offline-only. No broker/MT5/XM connection, order submission, or live execution is in scope.

## Required review questions

1. Can any public validation, consumption, replay, or recovery API still accept a caller-controlled wall-clock value, clock object, or forged sample?
2. Does `validate_and_consume_evidence()` acquire exactly one sample and use that same instant for freshness, sequence checks, result metadata, and persisted validation timestamp?
3. Does a missing, malformed, stale, unsynchronized, unauthenticated, or discontinuous clock fail closed before replay reads/writes? Verify database digest, checkpoint, and external anchor remain unchanged.
4. Does recovery-permit expiry/validity use the trusted clock, and can a caller forge a `RecoveryAuthorizationContext` to bypass expiry?
5. Is the process-installed authority one-time and sufficiently protected under the stated same-process-trusted threat model?
6. Is the Chrony parser correct for actual `chronyc -N tracking`, `sources`, and `authdata` output? Check edge cases for source names, selected-source markers, reach octal values, LastRx units, and authdata columns.
7. Is NTS authentication established robustly? In particular, verify Mode NTS, KeyID zero semantics, Type/KLen, Last, Atmp, NAK, Cook and CLen conditions.
8. Is `chronyc -h 127.0.0.1` truly loopback-only? Is `opencommands authdata` a read-only monitoring command and is the proposed `bindcmdaddress/cmdallow` configuration appropriately restricted?
9. Are uncertainty calculation, root delay/dispersion, stratum, source age, max offset, and tolerances conservative and technically correct?
10. Can a wall-clock step during sampling or between samples evade detection? Are monotonic and wall-clock samples ordered correctly?
11. Does explicit clock recovery only re-arm after fresh healthy NTS status and never lower or reset persisted replay watermarks/checkpoints/anchors?
12. Are there race conditions in authority installation, sampling, concurrent validation, or recovery?
13. Does the new implementation introduce any unintended broker/MT5/XM/network execution capability or weaken the offline static-audit boundary?
14. Are tests sufficient for restart behavior, source changes, provider failure, invalid samples, and no-write guarantees?

## Output format requested

Return a concise independent review with:
- **Critical / High / Medium / Low** severity for each finding;
- exact file path and line range;
- concrete attack or failure scenario;
- whether the issue is exploitable under the stated threat model;
- a minimal reproducer or test recommendation;
- whether the issue blocks F-7 code acceptance.

Do not infer that CI success proves the design secure. Do not silently modify code. If there are no findings, explicitly state what was reviewed and which deployment assumptions remain unverified.
