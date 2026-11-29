# INT-001 Remediation Round 3 — Design Document

**Branch:** `remediation/int001-r3-sequential-risk-verification` (from `e841887`)  
**Work Order:** INT-001 Round 3 — SIM-05 Sequential Equity Approval & Portfolio Risk Verification

---

## 1. Root Cause of SIM-05

In `PipelineOrchestrator.run_portfolio()` (orchestrator.py lines 337-354), all approvals are created with the **same initial equity**:

```python
for symbol, evaluation_time in symbol_times.items():
    ...
    signal = build_signal(signal_candidates[0])
    approval = self._build_approval(signal, initial_equity, run_id)  # SAME equity for all
```

But the simulation engine validates (SIM-05 at `engine.py` lines 317-327):
```python
equity_at_issue = self._equity_at(approval.approved_at)   # equity when approval issued
entry_equity = self._equity_at(entry_bar.start_time)      # equity at signal entry
if approval.equity != equity_at_issue or approval.equity != entry_equity:
    # REJECT: RISK_APPROVAL_EQUITY_MISMATCH
```

Since all approvals carry the **same initial equity** but the simulation equity changes after each trade, subsequent signals fail the equity check with `RISK_APPROVAL_EQUITY_MISMATCH`.

---

## 2. Design Options Considered

| Option | Description | Pros | Cons |
|--------|-------------|------|------|
| **1. Pre-compute equity trajectory** | Dry-run to project equity at each signal's entry; build approvals with correct equity | No engine changes; preserves all validations; deterministic | Requires dry-run simulation |
| 2. Deferred approval generation | Generate approvals inside engine at processing time with current equity | Simple concept | Major architectural change; moves approval logic to engine |
| 3. Equity trajectory in approval | Approval carries initial equity + expected deltas | Self-contained | Breaks frozen dataclass; complex validation |
| 4. Two-phase approval | Phase 1: pre-approvals; Phase 2: update equity | Minimal change | Requires mutable approval or two-step; breaks frozen dataclass |

**Selected: Option 1 — Pre-compute equity trajectory**

**Justification:**
- Zero changes to `TradeSimulationEngine` — preserves all existing validations
- Maintains approval identity/one-use semantics (approvals still created by orchestrator)
- Deterministic and testable — dry-run uses same logic as engine
- No weakening of SIM-05 or any risk control
- Minimal, isolated change in orchestrator only

---

## 3. Selected Design — Equity Trajectory Projection

### Algorithm

1. **Collect signals** in portfolio order (by `evaluation_time`, then `signal_id`)
2. **Determine entry bar** for each signal (first completed M1 bar at/after `evaluation_time`)
3. **Sort signals by entry time** (then `signal_id` for determinism) — matches engine processing order
4. **Dry-run equity projection:**
   - Start with `initial_equity`
   - For each signal in entry-time order:
     - Find the entry bar
     - Resolve trade outcome using engine's `_resolve` logic (deterministic)
     - Compute trade P&L using engine's cost logic
     - Update running equity
     - Record `equity_at_entry` for this signal
5. **Build approvals** with `equity_at_entry` for each signal

### Key Implementation Details

- Uses **same resolution logic** as engine (`_resolve` method) for deterministic projection
- Uses **same cost computation** (`compute_costs`, `conservative_exit_spread`) for P&L
- Projects **realized equity only** (closed trades) — matches engine's `_equity_at`
- Handles **OPEN/DATA_GAP** trades (no realized P&L until close)
- **Deterministic** — same inputs always produce same equity trajectory

### Integration Point

In `run_portfolio()`:
1. First pass: collect signals, entry bars, metadata (existing logic up to line 368)
2. **New:** Project equity trajectory → `signal_id -> equity_at_entry`
3. **Modified:** Build approvals with `equity_at_entry[signal.signal_id]`
4. Rest unchanged — single shared `simulation_engine.run()`

---

## 4. Implementation Plan

### Files to Modify

1. **`app/pipeline/orchestrator.py`** — Add `_project_equity_trajectory()` helper; modify `run_portfolio()`
2. **`tests/pipeline/conftest.py`** — Fix synthetic metadata for BTCUSD/ETHUSD (use appropriate tick sizes)
3. **`tests/pipeline/test_pipeline_portfolio_verification.py`** — Add/fix sequential trade tests

### Tests to Verify

| Test | Expected Behavior |
|------|-------------------|
| `test_sequential_quick_wins_daily_trade_cap` | 5 trades execute, 6th rejected with `DAILY_TRADE_LIMIT` |
| `test_loss_streak_cooldown` | 3 losses → cooldown; 4th rejected with `LOSS_STREAK_COOLDOWN` |
| `test_equity_check_prevents_sequential_trades` | **REMOVED** — constraint is now resolved |
| `test_deterministic_ordering` | Lower `signal_id` wins when timestamps equal |
| `test_drawdown_lock` | Documented as defense-in-depth (mathematically unreachable via consecutive losses) |

---

## 5. Synthetic Metadata Correction

Round 2 uses XAU-style metadata (tick_size=0.01, contract_size=100) for BTCUSD/ETHUSD.  
**Fix:** Use symbol-appropriate metadata:
- XAUUSD: tick_size=0.01, contract_size=100, tick_value=1
- BTCUSD: tick_size=0.01, contract_size=1, tick_value=1  
- ETHUSD: tick_size=0.01, contract_size=1, tick_value=1

---

## 6. Safety Confirmation

- ✅ SHADOW_SIM only — no broker, MT5, XM, network code
- ✅ G1 BLOCKED — no Foundation risk engine or database changes
- ✅ Phase 2.3 NOT AUTHORIZED — no live execution pathways
- ✅ No VPS or service modifications
- ✅ SIM-05 preserved exactly — equity validation unchanged
- ✅ Deterministic replay preserved — dry-run uses same logic
- ✅ Approval identity/one-use semantics preserved

---

## 7. Acceptance Criteria

- [ ] Full suite: 786+ passed, 1 skipped
- [ ] Pipeline suite: 46 passed, 1 skipped
- [ ] Sequential daily trade limit test passes (5 trades, 6th = DAILY_TRADE_LIMIT)
- [ ] Loss streak cooldown test passes (3 losses → cooldown, 4th = LOSS_STREAK_COOLDOWN)
- [ ] Drawdown lock documented as defense-in-depth with mathematical proof
- [ ] Cross-symbol deduplicator behavior verified
- [ ] Synthetic metadata corrected for BTCUSD/ETHUSD
- [ ] compileall OK, static audit PASS

---

## 8. Remaining Limitations (Post-Remediation)

1. **Daily drawdown lock** — mathematically unreachable via consecutive losses (3 × 0.5% = 1.5% < 2.0%)
2. **Cross-symbol deduplication** — StrategyEngine's Deduplicator uses geometry key including symbol, so cross-symbol duplicates are correctly treated as distinct
3. **Synthetic metadata** — P&L not broker-faithful; documented as arbitrary economics
3. **SIM-05 exact equity** — requires dry-run projection; adds minimal compute overhead (~ms)

---

This design resolves SIM-05 while preserving all safety boundaries and deterministic guarantees.