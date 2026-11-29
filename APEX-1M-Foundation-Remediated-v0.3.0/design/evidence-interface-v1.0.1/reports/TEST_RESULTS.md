# v1.0.1 test results

> **Historical snapshot warning:** The original 7c5d639 test counts below are retained for provenance only. They are not current acceptance evidence. The authoritative exact-commit run is the GitHub Actions run linked below.

## Current remediation verification snapshot

- Workflow: [APEX-1M offline verification and release candidate](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46258975164)
- Source commit: `0457af160e635041d807c6c0bacf9b6085a68cb6`
- Application suite: **740 passed**
- Evidence-interface v1.0.1 suite: **134 passed**
- Mutation checks: **21/21 targeted mutations classified KILLED**
- Evidence-interface offline AST audit: passed
- Release-candidate archive: built and independently verified
- Scope: synthetic/offline tests only; no broker, MT5, XM, VPS or live execution

The current snapshot above is superseded whenever the branch receives another commit. Consult the exact-commit Actions run before treating these results as current.

## Historical pre-R-1 local snapshot

The table below is retained as historical evidence from the earlier local run; it is superseded by the exact-commit CI results above.

| Group | Exit | Tests | Failures | Errors |
|---|---:|---:|---:|---:|
| all | 0 | 116 | 0 | 0 |
| recovery | 0 | 25 | 0 | 0 |
| volume | 0 | 4 | 0 | 0 |
| broker_date | 0 | 8 | 0 | 0 |
| replay | 0 | 7 | 0 | 0 |
| key_registry | 0 | 25 | 0 | 0 |
| isolation | 0 | 1 | 0 | 0 |
