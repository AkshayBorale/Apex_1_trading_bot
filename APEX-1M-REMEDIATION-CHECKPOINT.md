# APEX-1M Remediation Checkpoint — 2026-11-29

## Repository and PR state

- Repository: `AkshayBorale/Apex_1_trading_bot`
- F-4/F-7 reproduction PR: [PR #1](https://github.com/AkshayBorale/Apex_1_trading_bot/pull/1) — open, draft, unmerged.
- F-7 trusted-clock implementation PR: [PR #3](https://github.com/AkshayBorale/Apex_1_trading_bot/pull/3) — open, draft, unmerged; targets the PR #1 remediation branch.
- F-7 branch: `remediation/f7-trusted-clock-boundary`
- Latest F-7 branch head verified by CI at this checkpoint: `5644417f92994c5c5efb30ecefddaee5481c2983`
- Exact code commit validated by latest completed CI: `8ca2b4cb3be4069a1067dfe03f96d996a1026751`
- Commits after the tested code commit are documentation/checkpoint/review-handoff updates only; no runtime or test code changed after the tested commit.

## Latest completed exact-code CI

- Workflow run #126: https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46266726069
- Conclusion: SUCCESS
- Latest branch-head CI: run #141 validated `5644417f92994c5c5efb30ecefddaee5481c2983`, success.
- Latest branch-head artifact ID: `15312995322`; SHA-256: `9bc79089e9e7397efa93553e1e1bd385c61f7ef5379aca4e350eda20f43e458e`.
- Exact-code CI run #126 validated `8ca2b4cb3be4069a1067dfe03f96d996a1026751`.
- Application tests: 740 passed.
- Evidence-interface v1.0.1 tests: 163 passed.
- Targeted mutation probes: 21/21 detected.
- Python compilation: PASS.
- Application static audit: PASS (80 app modules parsed; offline boundary and migration call graph clean).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Artifact ID: `15312621795`
- Artifact name: `apex-offline-verification-d434a6902a874e00a8a9f952fe90a2b3c52560e1`
- Artifact SHA-256: `f3a4af42d9cc8792312a94c7d13e435f44df77a3af1c29193c04cda7b80d1997`
- Retention: 30 days.

The exact test report is in `design/evidence-interface-v1.0.1/reports/TEST_RESULTS.md` and `TEST_RESULTS.json`.

## Finding status

### F-4 — mutation classifier

Implemented in PR #1. Mutation outcomes use JUnit testcase-level evidence. A mutation is KILLED only when the specifically named testcase has the expected single assertion failure. Healthy baseline, setup errors, unrelated failures, skips, missing XML, and negative controls are handled explicitly.

### F-7 — caller-supplied clock poisoning

**Public API mitigation implemented; production deployment acceptance pending.**

- Public `validate_evidence()` and `validate_and_consume_evidence()` no longer accept caller-supplied `now` or a clock provider.
- One immutable sample flows through freshness, sequence validation, result metadata, and replay persistence.
- Recovery-permit expiry checks use the installed trusted clock; `RecoveryAuthorizationContext` no longer carries caller-supplied validation time.
- `ChronyNTSClock` validates Chrony synchronization, selected source allowlist, NTS authentication state, source freshness/reachability, uncertainty, and wall/monotonic consistency.
- Clock source ID, sample ID, and uncertainty are returned in `ValidationResult` but are not yet durably stored in replay-ledger columns; Claude should assess whether this is required for forensic audit.
- Missing/unhealthy clock authority returns `CLOCK_UNTRUSTED` before replay-state reads or mutations.
- Clock-failure tests assert unchanged ledger digest, checkpoint bytes, and external anchor.
- `install_host_clock_from_environment()` requires an explicit `APEX_TRUSTED_NTS_SOURCES` allowlist.
- `recover_host_clock_after_verified_health()` re-arms only after a fresh healthy Chrony/NTS sample and does not reset replay state.

**Not yet deployment-accepted:** actual Oracle VPS Chrony/NTS configuration, approved source allowlist, loopback `authdata` command permission, and trusted service bootstrap integration have not been verified. No VPS configuration has been changed. Claude independent security review is pending.

Review packet: `design/evidence-interface-v1.0.1/CLAUDE_F7_SECURITY_REVIEW.md`.

### F-9 — historical repository cleanup

No deletion was performed.

- `_work/histdata_v100/`: 1,610 tracked paths with historical source, tests, datasets, manifests, reports, packages, and review evidence.
- `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/`: 99 tracked paths containing old implementation, tests, fixtures, reports, and package artifacts.

Preserve both pending a content/reference audit and explicit owner approval. No files were removed.

## Safety and release boundaries

- Synthetic/offline evidence interface only.
- SHADOW_SIM only.
- No MT5/XM connection, broker communication, order submission, or live execution.
- No VPS, systemd service, firewall, or Chrony configuration was modified.
- Existing `gold-agent.service` and `mt5-wine.service` remain untouched.
- G1 remains BLOCKED.
- Phase 2.3 remains NOT AUTHORIZED.
- PR #1 and PR #3 remain draft and unmerged.

## Next sequence

1. Send `CLAUDE_F7_SECURITY_REVIEW.md` and PR #3 to Claude for independent review; ask for file/line-specific findings, not code changes, including whether clock provenance must be persisted in the replay ledger.
2. Obtain read-only Chrony/NTS host output using `CHRONY_NTS_DEPLOYMENT_REQUIREMENTS.md`.
3. Approve the actual source allowlist and loopback-only `authdata` command access.
4. Integrate `install_host_clock_from_environment()` into the eventual trusted service startup before any validation/recovery API.
5. Resolve Claude's findings and run exact-HEAD CI again.
6. Conduct the separate historical directory reference/content audit; request deletion approval only if archival alternatives are insufficient.
7. Keep both PRs draft and unmerged until independent review and acceptance.

