# SIM-06 and SIM-07 Remediation - Implementation Complete (v1.0.2)

## Summary of Changes

### SIM-06: Missing M1 Interval Detection
**Root cause**: `_resolve()` iterated forward bars without checking timestamp continuity, so missing M1 intervals were silently treated as target/stop hits.

**Fixes applied**:

1. **`app/simulation/enums.py`**:
   - Added `DATA_GAP = "DATA_GAP"` to `TradeResult` enum (line 55)
   - Added `EXIT_DATA_GAP = "EXIT_DATA_GAP"` to `EventType` enum (line 45)
   - Updated `TradeResult.resolved` property to treat `DATA_GAP` as unresolved: `return self not in (TradeResult.OPEN, TradeResult.DATA_GAP)` (line 59)

2. **`app/simulation/engine.py`**:
   - Added timestamp continuity check in `_resolve()`: returns `TradeResult.DATA_GAP` when `bar.start_time - prev_time > timedelta(minutes=1)` (line 568-569)
   - Updated `_execute()` to handle `DATA_GAP` result: emits `EXIT_DATA_GAP` event without PnL/cost calculation (lines 413-430)
   - Updated lifecycle check: `if result not in (TradeResult.OPEN, TradeResult.DATA_GAP)` to prevent position reset on DATA_GAP (line 544)

### SIM-07: Explicit Approval Origin Requirement
**Root cause**: `RiskApproval.origin` defaulted to `OPERATIONAL_FOUNDATION`, allowing implicit provenance without explicit specification.

**Fixes applied** (already present in the codebase):

1. **`app/simulation/models.py`**:
   - `MissingApprovalOrigin` exception class (line 35-36)
   - `RiskApproval.origin` defaults to `None` with validation in `__post_init__` (lines 253, 265-270)
   - Any `RiskApproval` constructed without explicit origin raises `MissingApprovalOrigin`

2. **`app/simulation/engine.py`**:
   - `_process_signal()` checks `if approval.origin is None` and rejects with `RISK_APPROVAL_MISMATCH` (lines ~631-638)

### Test Results
- **733 tests passed** across the full suite (724 previous + 9 new SIM-06/SIM-07 regression tests)
- No regressions from previous remediations (SIM-01 through SIM-05 preserved)
- SIM-06 and SIM-07 findings now properly detected and handled