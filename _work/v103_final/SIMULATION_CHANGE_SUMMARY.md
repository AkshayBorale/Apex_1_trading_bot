# Trade Simulation Engine v1.0.3 — Change Summary

Branch: `feature/market-data-engine-v1.0.0` · No commit, push or merge.

## v1.0.3 remediation (SIM-06, SIM-07, SIM-04 residual)

| Finding | Change |
|---|---|
| SIM-06 | Preserve the latest valid pre-gap M1 candle; structured `DataGap`; `GapClassification`; trusted `MarketCalendar`; `detect_gaps`; unresolved trades keep `exit_time`/`exit_price` `None`, create no realised P&L/equity and retain the one-position slot; no post-gap fallback |
| SIM-07 | `approval_from_decision` requires an explicit `origin` (no operational default); engine rejects non-`ApprovalOrigin` values; `RiskApproval.to_dict/from_dict` reject missing/null/empty/invalid origins and round-trip valid ones |
| SIM-04 residual | Observed exit spread is no longer floored at or replaced by the entry spread |
| SIM-07-F4 | `SimulationResult.digest()` now binds `approval_source`, `approval_intent_id` and `approval_origin` per trade, so runs differing only in approval authority cannot share a digest |
| Reporting | `OPEN` uses the final feed bar; every unresolved result is reported as unresolved with classification/evidence; digest includes `gap`, `last_price`, `unrealised_pnl` and approval provenance |
| Tests | New 34-test SIM-06/SIM-07 matrix; corrected the existing regression that asserted a fabricated `exit_price` |

See `SIMULATION_REMEDIATION_REPORT_V103.md` and `SIMULATION_RELEASE_NOTES_V103.md`.
Tests: **139 simulation / 773 total**. No commit, push or merge was performed.

## v1.0.2 remediation (SIM-06 … SIM-07)

| Finding | Change |
|---|---|
| SIM-06 | Missing M1 interval detection: timestamp continuity check in `_resolve()` returns `DATA_GAP`; `_execute()` emits `EXIT_DATA_GAP` event; lifecycle preserves position during unresolved DATA_GAP |
| SIM-07 | Explicit approval origin requirement: `RiskApproval.origin` defaults to `None` with `__post_init__` validation raising `MissingApprovalOrigin`; engine rejects null/missing/invalid origin with `RISK_APPROVAL_MISMATCH` |

See `SIMULATION_REMEDIATION_REPORT_V101.md` (updated for v1.0.2) and `IMPLEMENTATION_SUMMARY.md`. Tests: 99 simulation / 733 total.

## v1.0.1 remediation (SIM-01 … SIM-05)

| Finding | Change |
|---|---|
| SIM-01 | Signal/approval/intent identity all must match; consumed-intent guard |
| SIM-02 | Risk-engine import removed; `FoundationRiskGate` disabled; database never opened |
| SIM-03 | UTC day-boundary equity ledger including cross-midnight closes; sticky lock |
| SIM-04 | Independent entry/exit spread observations and conservative exit policy |
| SIM-05 | Approval equity must equal the simulation snapshot at issue and entry |

See `SIMULATION_REMEDIATION_REPORT_V101.md`. Tests: 90 simulation / 724 total.

## v1.0.0 initial delivery

## Added

| Path | Purpose |
|---|---|
| `app/simulation/__init__.py` | Public package exports |
| `app/simulation/enums.py` | Price/data basis, event/result types, rejection codes |
| `app/simulation/models.py` | Quote bar, approval, cost schedule, config, events, trades, result |
| `app/simulation/costs.py` | Contract value, spread extraction, cost breakdown |
| `app/simulation/risk.py` | Public Foundation risk-engine adapter |
| `app/simulation/engine.py` | Deterministic offline simulation lifecycle |
| `app/simulation/reporting.py` | JSON/Markdown reporting and cost tiers |
| `tests/simulation/support.py` | Deterministic fixtures |
| `tests/simulation/test_simulation_*.py` | 54 unit/integration/adversarial tests |
| `tools/trade_simulation_report.py` | Synthetic report generator |
| `tools/trade_simulation_audit.py` | Offline-boundary audit |
| `tools/build_simulation_package.py` | Standalone ZIP + SHA-256 manifest |
| `SIMULATION_ARCHITECTURE.md` | Architecture and data flow |
| `SIMULATION_API_INTERFACE.md` | Public API, inputs, outputs, rejection codes |
| `SIMULATION_EXECUTION_COST_MODEL.md` | Pricing, sizing, ambiguity, cost tiers |
| `SIMULATION_TEST_REPORT.md` | Commands, counts, coverage, limitations |
| `SIMULATION_LIMITATIONS.md` | Explicit remaining limitations |
| `SIMULATION_PROTECTED_HASH_COMPARISON.md` | Byte-identical protected files |
| `reports/SIMULATION_SYNTHETIC_REPORT.md` + JSON/determinism | Synthetic and determinism outputs |

## Not changed

No file in `app/strategy/`, `app/market_data/`, `app/config.py`, `app/models.py`,
`app/db.py`, `app/risk_engine.py` or `app/symbol_validator.py` was modified.
No baseline EA, Magic 1001, MT5/XM, VPS or systemd code was touched. No schema
or migration was added. No existing test was weakened, skipped or deleted.

## Behavioral decisions

* Signals are accepted only from Strategy Engine v1.0.1 / config v1.0.1 and
  must carry a HEALTHY, metadata-matched source.
* The simulator consumes, but never creates, an authoritative `RiskDecision`.
  Missing, stale, unapproved or over-budget decisions reject the trade.
* Entry is at the executable open of the first completed bar at/after signal
  evaluation; exits start on the next bar. Same-bar stop/target = STOP.
* Base spread cost is one observed spread per round trip. 2x/3x are stress.
* Commission, swap and slippage are `UNAVAILABLE` unless explicitly supplied;
  no fully adjusted tier is reported without all three.
* No persistence. The Foundation schema is protected and simulation records
  must not share live/broker tables; deterministic replay is the restart path.

## Verification

54 simulation tests and 688 total tests pass from the source tree and from a
clean ZIP extraction. `compileall`, `tools/static_audit.py`,
`tools/trade_simulation_audit.py`, the synthetic report determinism check and
the per-file SHA-256 check all exit 0. 13 protected hashes are unchanged.

## Status

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Execution remains
SHADOW_SIM only. No live or Demo execution was performed. The existing Magic
1001 baseline remains untouched. This is not a claim of profitability,
production readiness, Demo readiness or live readiness.
