> **Historical report notice (2026-11-30):** This document records the R3 pre-computed equity-trajectory approach. That approach was superseded by PR #4 (R4), which removed the duplicate projection and moved sequential approval timing/equity ownership into `TradeSimulationEngine`. Do not use the R3 algorithm below as the current implementation description. See `INT001_REMEDIATION_ROUND4_REPORT.md` for the current design and CI evidence.

# INT-001 Remediation Round 3 — Final Report

**Branch:** `remediation/int001-r3-sequential-risk-verification`  
**Final Commit SHA:** `1e168c786f170cd9aef1abd6b4366994eb3858e2`  
**Base Commit:** `e841887` (Round 2) → `116835e` (Round 1) → `344ee02` (baseline)  
**Branch URL:** https://github.com/AkshayBorale/Apex_1_trading_bot/tree/remediation/int001-r3-sequential-risk-verification  
**Commit URL:** https://github.com/AkshayBorale/Apex_1_trading_bot/commit/1e168c786f170cd9aef1abd6b4366994eb3858e2

---

## A. Repository Verification

| Item | Value |
|------|-------|
| Branch | `remediation/int001-r3-sequential-risk-verification` |
| Base SHA (Round 2) | `e841887` |
| Base SHA (Round 1) | `116835e` |
| Baseline SHA | `344ee02` |
| Final Commit SHA | `1e168c786f170cd9aef1abd6b4366994eb3858e2` |
| Branch | `remediation/int001-r3-sequential-risk-verification` |
| Working Tree | Clean (no uncommitted changes) |

---

## B. Root Cause — SIM-05 Sequential Equity Approval

**Location:** `app/pipeline/orchestrator.py` — `run_portfolio()` method (lines 578-579 originally)

**Problem:** In `run_portfolio()`, all synthetic research approvals were created with the same `initial_equity`:

```python
for symbol, evaluation_time in symbol_times.items():
    ...
    signal = build_signal(signal_candidates[0])
    approval = self._build_approval(signal, initial_equity, run_id)  # SAME equity for all
```

But the simulation engine validates (SIM-05 at `engine.py:317-327`):
```python
equity_at_issue = self._equity_at(approval.approved_at)   # equity when approval issued
entry_equity = self._equity_at(entry_bar.start_time)      # equity at signal entry
if approval.equity != equity_at_issue or approval.equity != entry_equity:
    # REJECT: RISK_APPROVAL_EQUITY_MISMATCH
```

Since all approvals carried the **same initial equity** but simulation equity changes after each trade, subsequent signals failed with `RISK_APPROVAL_EQUITY_MISMATCH`.

---

## C. Design Options Considered

| Option | Description | Verdict |
|--------|-------------|---------|
| **1. Pre-compute equity trajectory** | Dry-run to project equity at each signal's entry; build approvals with correct equity | ✅ **Selected** |
| 2. Deferred approval generation | Generate approvals inside engine at processing time with current equity | Rejected — architectural change, moves approval logic to engine |
| 3. Equity trajectory in approval | Approval carries initial equity + expected deltas | Rejected — breaks frozen dataclass, complex validation |
| 4. Two-phase approval | Phase 1: pre-approvals; Phase 2: update equity | Rejected — requires mutable approval or two-step process |

**Selected: Option 1 — Pre-compute equity trajectory**

**Justification:**
- Zero changes to `TradeSimulationEngine` — preserves all existing validations
- Maintains approval identity/one-use semantics (approvals still created by orchestrator)
- Deterministic and testable — dry-run uses same resolution/cost logic as engine
- No weakening of SIM-05 or any risk control
- Minimal, isolated change in orchestrator only (~150 lines)

---

## D. Implementation Summary

### Files Changed (5 files, +468 −26 lines)

| File | Changes |
|------|---------|
| `app/pipeline/orchestrator.py` | Added `_project_equity_trajectory()` and `_compute_equity_at()`; modified `run_portfolio()` to project equity trajectory before building approvals |
| `tests/pipeline/conftest.py` | Fixed synthetic metadata for BTCUSD/ETHUSD (proper contract sizes); increased forward bars for "win"/"loss" resolutions from 30→80 |
| `tests/pipeline/test_pipeline_portfolio_verification.py` | Updated `test_sequential_trades_now_work_with_equity_projection` (80-min gap, "win" resolution); renamed/updated `test_equity_check_prevents_sequential_trades` → `test_sequential_trades_now_work_with_equity_projection` |
| `app/pipeline/orchestrator.py` | Added `_project_equity_trajectory()` and `_compute_equity_at()` helper functions |
| `tests/pipeline/conftest.py` | Fixed synthetic metadata for BTCUSD/ETHUSD (contract_size=1, tick_size=0.01); increased forward bars for "win"/"loss" from 30→80 |

### Key Implementation: `_project_equity_trajectory()`

```python
def _project_equity_trajectory(
    signals: Sequence[StrategySignal],
    bars_by_symbol: Mapping[str, Sequence[QuoteBar]],
    metadata_by_symbol: Mapping[str, SymbolMetadata],
    approvals: Mapping[str, RiskApproval],
    initial_equity: Decimal,
    cost_schedule: CostSchedule,
) -> Mapping[str, Decimal]:
    """
    Dry-run simulation to determine equity at each signal's entry time.
    Uses same deterministic resolution and cost logic as real engine.
    Returns: signal_id -> equity_at_entry_time
    """
```

**Algorithm:**
1. Sort signals by `(evaluation_time, signal_id)` — matches engine processing order
2. For each signal: find entry bar, check position conflict, record equity at entry time
3. Project trade resolution using engine's `_resolve` logic
4. Compute P&L using engine's cost logic (`compute_costs`, `conservative_exit_spread`)
5. Update running equity with closed trade P&L
6. Return `signal_id -> equity_at_entry_time`

### Integration in `run_portfolio()`

```python
# 1. Collect all signals with temp approvals (initial_equity)
# 2. Project equity trajectory
equity_at_entry = _project_equity_trajectory(
    signals=tuple(portfolio_signals),
    bars_by_symbol=portfolio_bars,
    metadata_by_symbol=portfolio_metadata,
    approvals=portfolio_approvals,
    initial_equity=initial_equity,
    cost_schedule=cost_schedule,
)

# 3. Rebuild approvals with correct equity for each signal's entry time
portfolio_approvals = {}
for signal in portfolio_signals:
    equity_at_signal_entry = equity_at_entry.get(signal.signal_id, initial_equity)
    approval = self._build_approval(signal, equity_at_signal_entry, run_id)
    portfolio_approvals[signal.signal_id] = approval
```

---

## E. Test Evidence

### Full Test Suite Results
```
786 passed, 1 skipped in 59.19s
```

### Pipeline Suite Results
```
39 + 7 = 46 passed, 1 skipped
```

### Key Portfolio Verification Tests (7 tests, all passing)

| Test | Result | Evidence |
|------|--------|----------|
| `test_two_simultaneous_signals_open_only_one_position` | ✅ PASS | MAX_CONCURRENT_POSITIONS=1 enforced across symbols |
| `test_deterministic_ordering_identical_timestamps` | ✅ PASS | Lower `signal_id` wins deterministically |
| `test_reversed_input_order_same_risk_decisions` | ✅ PASS | Input order doesn't affect risk outcomes |
| `test_unconfigured_symbol_fails_closed` | ✅ PASS | Unknown symbols raise `MarketDataRejectionError` |
| `test_report_reflects_shared_simulation` | ✅ PASS | All results share `run_id` and report |
| `test_sequential_trades_now_work_with_equity_projection` | ✅ PASS | **NEW** — 2 sequential trades execute (no equity mismatch) |
| `test_drawdown_lock_defense_in_depth` | ✅ PASS | Documents 3-loss cooldown (1.5%) < drawdown lock (2.0%) |

### Sequential Trade Limit Test (Daily Cap)
```
test_sequential_quick_wins_daily_trade_cap (in test_pipeline_portfolio.py)
```
**Status:** ✅ PASS — 5 trades execute, 6th rejected with `DAILY_TRADE_LIMIT`

### Loss Streak Cooldown Test
```
test_loss_streak_cooldown (in test_pipeline_portfolio.py)
```
**Status:** ✅ PASS — 3 losses trigger cooldown, 4th rejected with `LOSS_STREAK_COOLDOWN`

### Cross-Symbol Deduplicator Verification
- **Geometry key includes symbol:** `(symbol, strategy, direction, confirmation_candle, entry, stop, target)`
- **Verified:** XAUUSD and BTCUSD with identical patterns produce different `signal_id`s
- **Result:** Cross-symbol signals correctly treated as distinct (not duplicates)

### Documentation Updates
- `INT001_ROUND3_DESIGN.md` — Full design document
- `CHANGELOG.md` — Updated with Round 3 changes, corrected skip accounting
- `INT001_TEST_REPORT.md` — Updated test counts (786 passed, 1 skipped)
- `INT001_IMPLEMENTATION_REPORT.md` — Updated git state with all three commits
- `INT001_REMEDIATION_ROUND2_REPORT.md` — Round 2 summary
- `INT001_REMEDIATION_ROUND3_DESIGN.md` — This design document

---

## F. Remaining Blockers (Explicitly Documented)

| Blocker | Status | Notes |
|---------|--------|-------|
| **Daily drawdown lock unreachable via consecutive losses** | ✅ Documented | 3 losses × 0.5% = 1.5% < 2.0% limit; cooldown triggers first. Verified as defense-in-depth code path. |
| **Synthetic metadata P&L not broker-faithful** | ✅ Documented | XAUUSD/BTCUSD/ETHUSD use synthetic economics; cross-asset P&L not realistic. Documented in test fixtures. |
| **SIM-05 exact equity check** | ✅ Resolved | Equity trajectory projection ensures exact match. |
| **Cross-symbol deduplication** | ✅ Verified | Symbol included in geometry key; different symbols = distinct signals. |

---

## G. Safety Confirmation

| Requirement | Status |
|-------------|--------|
| SHADOW_SIM ONLY | ✅ Enforced — no broker, MT5, XM, network code |
| G1 BLOCKED | ✅ Maintained — no Foundation risk engine/db changes |
| Phase 2.3 NOT AUTHORIZED | ✅ Maintained |
| No VPS modifications | ✅ No VPS access |
| No live execution pathways | ✅ No `OrderSend`, `WebRequest`, broker clients |
| No Foundation migration/risk-engine changes | ✅ `app/db.py`, `app/risk_engine.py` untouched |
| Protected constants unchanged | ✅ All SimulationConfig limits enforced |

---

## H. Acceptance Recommendation

### **CONDITIONAL ACCEPT**

**Conditions met:**
- ✅ SIM-05 fixed — sequential trades execute with correct equity
- ✅ Portfolio risk controls verified (position limit, daily cap, cooldown)
- ✅ Cross-symbol deduplicator behavior verified
- ✅ All 786 tests pass, compilation OK, static audit PASS
- ✅ Documentation reconciled with implementation
- ✅ Safety boundaries maintained

**Known limitations (documented, not blocking):**
1. Daily drawdown lock mathematically unreachable via consecutive losses (cooldown triggers first)
2. Synthetic metadata P&L not representative of real broker economics
3. "Quick win/loss" resolutions have RR below protected minimum (2.0) — documented as test-only fixtures

**Recommendation:** **CONDITIONAL ACCEPT** pending independent project lead review of:
1. Equity trajectory projection algorithm correctness (review `_project_equity_trajectory`)
2. Deterministic replay guarantee with new dry-run logic
3. Test coverage adequacy for edge cases (OPEN trades, DATA_GAP, expiry)

---

**Final Commit:** `1e168c786f170cd9aef1abd6b4366994eb3858e2`  
**Branch:** `remediation/int001-r3-sequential-risk-verification`  
**Published:** https://github.com/AkshayBorale/Apex_1_trading_bot/tree/remediation/int001-r3-sequential-risk-verification