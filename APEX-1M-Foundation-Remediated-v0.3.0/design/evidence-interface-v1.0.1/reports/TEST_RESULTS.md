# v1.0.1 test results

## Latest verified CI run

- Workflow: [APEX-1M offline verification and release candidate](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46208802806)
- Source commit: `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7`
- Runner: GitHub Actions, Ubuntu, Python 3.12
- Application suite: **740 passed**, 0 failures, 3.79 seconds
- Evidence-interface v1.0.1 suite: **119 passed**, 0 failures, 1.97 seconds
- `compileall`: passed
- Offline runtime-boundary static audit: passed
- Scope: synthetic/offline tests only; no broker, MT5, XM, VPS or live execution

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
