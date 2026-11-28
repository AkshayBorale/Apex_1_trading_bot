# APEX-1M Trade Simulation Engine v1.0.1 — Independent Review Remediation

Status: **OFFLINE / SHADOW_SIM ONLY**. G1 remains **BLOCKED**. Phase 2.3 remains
**NOT AUTHORIZED**. No live or Demo execution exists, was performed or can be
performed by this module. No profitability, production-readiness or Demo
readiness is claimed. No commit, push or merge was made.

Scope: the five findings SIM-01 … SIM-05 raised against
`APEX-1M-Trade-Simulation-Engine-v1.0.0`. No strategy filter, ML model, broker
connection, execution function, new risk rule or unrelated architecture was
added.

## 1. Reproduction against the exact v1.0.0 package

The supplied `APEX-1M-Trade-Simulation-Engine-v1.0.0.zip` was extracted to a
clean directory and driven by a standalone probe. Every finding reproduced.
Raw output: `reports/SIMULATION_V100_FINDINGS_REPRODUCTION.txt`.

| Finding | v1.0.0 observed behaviour | Verdict |
|---|---|---|
| SIM-01 | Approval whose outer `signal_id` matched but whose `decision.intent_id` named a different intent produced **1 trade, 0 rejections** | Confirmed |
| SIM-02 | `FoundationRiskGate.decide()` approved against a temporary Foundation DB and left **1 `broker_audit_log` row + 1 `position_reservations` row** | Confirmed |
| SIM-03 | A position opened 23:57 that gapped through its stop at 00:00 for **−2.2%** did **not** lock the new UTC day; the next-day signal was accepted | Confirmed |
| SIM-04 | Entry spread 2 / exit spread 10 charged **4.00** instead of the correct round-trip **12.00** (entry spread reused for the exit) | Confirmed |
| SIM-05 | Approval equity **9999** against simulation equity **10000** produced a trade with no rejection | Confirmed |

## 2. What changed

| File | Change |
|---|---|
| `app/simulation/enums.py` | Adds `ApprovalOrigin` and `RISK_APPROVAL_EQUITY_MISMATCH` |
| `app/simulation/models.py` | `RiskApproval.origin`; `SimulatedTrade.approval_origin`, `entry_spread`, `exit_spread` |
| `app/simulation/risk.py` | Risk engine import removed; `FoundationRiskGate` now fails closed; `approval_identity_problem` and guarded `approval_from_decision` |
| `app/simulation/costs.py` | Independent entry/exit spread accounting, conservative exit-spread policy, mid/executable reconciliation |
| `app/simulation/engine.py` | Three-identity binding, consumed-intent guard, equity-snapshot binding, UTC day-boundary equity ledger, per-side spread reconstruction |
| `app/simulation/reporting.py` | Reports approval origin and observed spreads per trade |
| `app/simulation/__init__.py` | Exports `ApprovalOrigin`; version 1.0.1 |
| `tests/simulation/support.py` | Approval fixture takes equity/intent/origin explicitly; labelled `RESEARCH_SYNTHETIC` |
| `tests/simulation/test_simulation_risk_identity.py` | New — SIM-01 and SIM-05 adversarial tests |
| `tests/simulation/test_simulation_daily_baseline.py` | New — SIM-03 midnight regressions |
| `tests/simulation/test_simulation_variable_spread.py` | New — SIM-04 spread regressions |
| `tests/simulation/test_simulation_foundation_isolation.py` | New — SIM-02 non-mutation and isolation |
| `tests/simulation/test_simulation_integration.py` | Gate tests replaced by isolation/safe-path tests |
| `tests/simulation/test_simulation_portfolio.py` | Equity snapshots supplied explicitly (thresholds unchanged) |
| `tests/simulation/test_simulation_determinism.py` | Equity snapshots supplied explicitly |
| `tools/trade_simulation_report.py` | Synthetic approvals solved to the simulator's equity ledger; research origin |
| `tools/build_simulation_package.py` | v1.0.1 package name and document set |

No protected file, Foundation risk rule, capital constant, Market Data Engine
file, Strategy Engine file, Magic 1001 bot file or database schema was modified.

## 3. SIM-01 — risk decision intent binding (HIGH)

**Requirement.** `StrategySignal.signal_id`, `RiskApproval.signal_id` and
`RiskApproval.decision.intent_id` must be the same value before entry.

**Correction.** `approval_identity_problem()` rejects a non-`RiskApproval`, a
wrong outer `signal_id`, an empty `intent_id` or a mismatched `intent_id`.
The engine also records consumed intents, so an intent that already produced an
entry cannot be spent twice. `RiskApproval` still validates its decision type,
boolean verdict, non-empty intent and numeric risk percent at construction.
`approval_from_decision()` refuses to re-label a decision for another signal.

**Tests.** `tests/simulation/test_simulation_risk_identity.py` — correct outer
ID with wrong intent, empty intent (construction and forged), different intent,
wrong signal ID, decision reused for a second signal, wrapper relabelling. No
malformed or mismatched approval produces a trade.

## 4. SIM-02 — operational Foundation side effects (HIGH)

**Inspection.** `FoundationRiskGate.decide()` called
`evaluate_risk_proposal()`, whose call graph reaches
`reserve_apex_position()` (operational position slot) and `log_audit_event()`
(append-only `broker_audit_log`), plus daily-lock reads/writes through
`ApexDB`/`update_daily_equity_only`. A hypothetical simulation therefore mutated
operational state.

**Correction.** The simulator no longer imports or calls the risk engine or the
database. `FoundationRiskGate` remains only as a fail-closed stub that raises
`OperationalRiskGateForbidden`; it has no code path to the risk engine.
Approvals are externally supplied and labelled:
`OPERATIONAL_FOUNDATION` (issued elsewhere by the operational engine) or
`RESEARCH_SYNTHETIC` (research policy, never Foundation authority). No fake
Foundation approval is manufactured.

**Proof.** `test_simulation_does_not_create_update_or_reserve_foundation_rows`
monkeypatches `app.risk_engine.evaluate_risk_proposal` to raise on any call,
runs a full simulation with an `OPERATIONAL_FOUNDATION` approval, and asserts
the Foundation database byte hash, row counts (`broker_audit_log`,
`position_reservations`, `order_intents`, `daily_risk_state`) and daily-state
values are identical before and after. A rejected/duplicate run is checked the
same way. A static test asserts no simulation module names `risk_engine` or
`app.db`. See `SIMULATION_DATABASE_NON_MUTATION_REPORT.md` and
`SIMULATION_RISK_APPROVAL_INTEGRATION.md`.

## 5. SIM-03 — daily drawdown baseline (HIGH)

**Correction.** Every symbol feed is replayed against a deterministic realised
equity ledger keyed by trade exit time. A UTC day's opening equity is
`initial_equity + Σ realised P&L of trades closed strictly before 00:00 UTC`.
Current equity includes trades opened on a previous day that closed after
midnight, so their loss counts toward the new day's drawdown. The lock is a
sticky per-UTC-day set: once `(day_open − equity) / day_open ≥ 2.0%`, every
later signal that day is rejected, and nothing resets it intraday. No system
clock is read; a bar at exactly 00:00 belongs to the new day, and an exit at
exactly 00:00 counts in the new day's realised flow.

**Tests.** `tests/simulation/test_simulation_daily_baseline.py` — cross-midnight
loss, cross-midnight profit, loss-triggered lock, signals before and after
midnight, sticky lock for the rest of the day, exact-midnight determinism, and
repeated/reversed replay identity. Report:
`SIMULATION_CROSS_MIDNIGHT_DRAWDOWN_REPORT.md`.

## 6. SIM-04 — variable spread accounting (MEDIUM)

**Correction.** Entry spread is observed on the entry bar; exit spread on the
exit bar. The round-trip charge is `(entry_spread + exit_spread) / 2` per unit
of price, so the mid-reference P&L minus the charge equals the executable-side
P&L exactly; `compute_costs` reconciles that identity and raises if it breaks.
`spread_multiplier` 1x remains the base, 2x/3x remain separate stress.

**Intrabar exit policy.** OHLC does not reveal the spread at the moment a stop
or target is touched. The deterministic, conservative policy uses the exit
bar's first observable spread (`ask.open − bid.open`) and never charges less
than the entry spread. No tick data is invented. MID-only feeds still require an
explicit observed spread, are marked `approximate`, and keep missing spread
unavailable.

**Tests.** `tests/simulation/test_simulation_variable_spread.py` — 2/10, 10/2
(floored to 10), equal spreads, long and short, stop and target exits, and
1x/2x/3x stress. Report: `SIMULATION_VARIABLE_SPREAD_TEST_REPORT.md`.

## 7. SIM-05 — approval equity identity (MEDIUM)

**Definition.** `RiskApproval.equity` is the account equity the issuer saw on
the simulator's own basis: `initial_equity + realised P&L of trades closed at or
before the approval timestamp`. It is a `Decimal`, finite and positive (model
validated), with a UTC `approved_at`.

**Correction.** At entry the engine requires the approval equity to equal both
the equity at approval time and the equity at the simulated entry. A higher,
lower, stale or changed snapshot fails closed with
`RISK_APPROVAL_EQUITY_MISMATCH`. The risk budget is then computed from that
verified entry equity. The 0.5% cap is unchanged and no more permissive budget
is derived.

**Tests.** Exact match, equity higher/lower, stale after a prior trade, change
between approval and entry, correct snapshot after a prior trade, positive and
finite requirement, naive timestamp rejection.

## 8. Regression preservation

All protected limits and behaviours are unchanged and still asserted: 0.5% risk,
2.0% daily lock, one concurrent position, five entries per UTC day, three-loss
30-minute cooldown, 20% spread-to-stop guard, minimum 1:2 reward/risk,
minimum-lot overflow rejection, no martingale/grid/averaging, conservative
same-candle stop-before-target, and unavailable costs staying unavailable.
`SimulationConfig` still refuses any weaker limit. Three existing portfolio and
determinism fixtures now declare the equity snapshot their approval actually
saw; their assertions and thresholds are unchanged and stronger, not relaxed.

## 9. Verification (from source and clean ZIP extraction)

| Command | Exit | Result |
|---|---:|---|
| `python3 -m pytest tests/simulation -q -ra` | 0 | **90 passed** |
| `python3 -m pytest tests/ -q -ra` | 0 | **724 passed** |
| `python3 -m compileall -q app/simulation tools` | 0 | compiles |
| `python3 tools/trade_simulation_audit.py` | 0 | PASS (7 modules) |
| `python3 tools/static_audit.py` | 0 | PASS (80 app modules) |
| `python3 tools/strategy_documentation_audit.py` | 0 | PASS |
| `python3 tools/trade_simulation_report.py` | 0 | PASS, digest `85f96611d97136642cc9593055978b9ec297f92732c7e34dcc29e4f5bdcbbd43` |

Targeted remediation tests: operational-database non-mutation, intent-mismatch
adversarial, cross-midnight drawdown, variable entry/exit spread, equity-snapshot
mismatch, and reversed-order determinism all pass. Full output:
`reports/SIMULATION_TEST_OUTPUT.txt`,
`reports/SIMULATION_TEST_OUTPUT_V101_SIM.txt`.

Baseline previously at 634 tests; the simulation suite grew from 54 to 90.

## 10. Protected files

All 13 protected files are byte-identical to the supplied baseline; no hash was
updated to approve a change. See `SIMULATION_PROTECTED_HASH_COMPARISON.md`.

## 11. Remaining limitations

1. No broker BID/ASK history, commission, swap or realised slippage is
   available, so the synthetic report remains synthetic and the fully adjusted
   tier stays `UNAVAILABLE`.
2. The daily baseline uses the UTC calendar day, not a broker trading calendar;
   this is an offline substitute and is not broker-date support.
3. Intrabar spread at a stop/target touch is unobservable from OHLC; the
   documented conservative policy approximates it from the exit bar's first
   observation and never charges below the entry spread.
4. Approvals are trusted to be honestly labelled. The simulator verifies
   identity and equity but cannot prove that an `OPERATIONAL_FOUNDATION`
   approval really came from the operational process; that is the issuer's
   responsibility, and the simulator never creates one itself.
5. No persistence: determinism is replay-based, and simulation records are not
   written to the protected Foundation database.

## 12. Package

Name: `APEX-1M-Trade-Simulation-Engine-v1.0.1.zip`. Per-file SHA-256 hashes are
in `SIMULATION_PACKAGE_SHA256.txt`. The archive digest is recorded outside the
archive (an archive cannot contain its own hash) and is stated in the delivery
message and `APEX-1M-Trade-Simulation-Engine-v1.0.1.zip.sha256`.

Operational Foundation database state was **untouched** by the simulation.
