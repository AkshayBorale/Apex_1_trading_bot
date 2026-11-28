# Test catalog

All scenario IDs map to one isolated threat and exact expected result; see `SCENARIO_TRACEABILITY.md` for fixture, validator, and test path.

| ID group | Coverage | Outcome |
|---|---|---|
| B15, B33, C02, D04, E08, H12 | Mandatory review scenarios | Scenario-specific rejections, except H12 where local HMAC may verify but broker origin rejects |
| HED01–HED05 | APEX and foreign ownership under hedging; unknown ownership | Synthetic acceptance for known separate ownership; unknown rejects |
| NET01–NET03 | Foreign target-symbol blocking under netting | Target foreign exposure rejects; other-symbol foreign exposure does not |
| COST01–COST04 | Duplicate commission/swap identity and price-included spread/slippage | Duplicate rejects; already-in-price components add zero |
| SEQ01–SEQ05 | Same-sequence conflict, duplicate, wrong account, missing state, older backup | Conflict/replay/account/gap/audit rejection |

Additional focused tests exercise structured completeness fields, reservation identity and absence, rollover continuity, drawdown threshold, unsupported currencies, FX direction, future/stale evidence, and cross-account evidence. No result is promoted beyond the offline synthetic contract.
