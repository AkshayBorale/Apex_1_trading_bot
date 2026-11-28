# APEX-1M Strategy Engine — Decision Codes (v1.0.1)

Codes are stable strings (`app/strategy/enums.py`). They are never renumbered
and never reused for a different meaning. Every candidate, every trace and every
NO_TRADE carries codes together with a `Requirement` (`MANDATORY` / `OPTIONAL` /
`INFORMATIONAL`) and an `EvidenceOutcome` (`PASSED` / `FAILED` / `MISSING`).

`MISSING` is not `FAILED`: optional evidence that simply does not exist (for
example exchange volume) is recorded as missing and excluded from scoring, not
turned into a rejection.

---

## 1. Data and snapshot

| Code | Emitted by | Meaning |
|---|---|---|
| `DATA_NOT_ELIGIBLE` | data-quality filter | Snapshot is not `strategy_eligible`; no strategy is evaluated |
| `STALE_MARKET_DATA` | data-quality filter | Tick or candle exceeds the staleness bound |
| `M1_NOT_AVAILABLE` | data-quality filter | No completed M1 series |
| `M5_NOT_AVAILABLE` | data-quality filter | No completed M5 series |
| `INCOMPLETE_CANDLE` | candle filter / adapter | Entry candle is not complete |
| `INVALID_CANDLE` | candle filter | OHLC relationships are impossible |
| `INVALID_METADATA` | data-quality filter | Symbol metadata invalid or version-mismatched |
| `INSUFFICIENT_HISTORY` | regime detector | Not enough completed candles for indicators |
| `PROVIDER_LIMITATION` | data-quality filter | A declared provider gap/limitation prevents evaluation |

## 2. Regime

| Code | Meaning |
|---|---|
| `UNKNOWN_REGIME` | Regime could not be established; not tradable |
| `REGIME_NOT_ELIGIBLE` | Regime established but exposes no strategy for this setup |
| `TREND_NOT_CONFIRMED` | EMA relationship/slope/structure did not establish a trend |
| `RANGE_NOT_CONFIRMED` | Boundaries did not qualify (width, touches, compression) |
| `RANGE_INVALIDATED` | Price closed outside a previously valid range |
| `BREAKOUT_NOT_CONFIRMED` | Consolidation valid but no confirmed close beyond the boundary |
| `FALSE_BREAKOUT` | Wick beyond the boundary with a close back inside |
| `HIGH_VOLATILITY` | Unconfirmed volatility shock (or ATR unusable) |
| `LOW_VOLATILITY` | Movement insufficient for the intended setup |

## 3. Strategy conditions

| Code | Meaning |
|---|---|
| `PULLBACK_NOT_CONFIRMED` | No qualifying pullback into the value zone |
| `RETEST_FAILED` | Prior breakout absent, boundary lost, or no rejection candle |
| `ENTRY_TOO_EXTENDED` | Entry candle or distance from the value zone is a chase |
| `LOW_MOMENTUM` | Candle body / close location / opposing wick insufficient |
| `STOP_INVALID` | Stop too close, too far, structurally meaningless or misaligned |
| `TARGET_INVALID` | Target cannot be placed in the trade direction |
| `RR_BELOW_MINIMUM` | Net reward/risk below `min_reward_risk` (1:2) |
| `STRUCTURE_INVALIDATED` | The structural premise of the setup no longer holds |

## 4. Portfolio and lifecycle

| Code | Meaning |
|---|---|
| `SPREAD_TOO_HIGH` | Spread invalid, above the tick cap, or > 20% of stop distance |
| `DUPLICATE_SIGNAL` | Same symbol/strategy/direction/candle, identical geometry, or the same breakout event identity |
| `CONFLICTING_SIGNAL` | Opposite direction on the same symbol and candle |
| `CANDIDATE_EXPIRED` | Watchlist setup passed its expiry |
| `QUALITY_BELOW_THRESHOLD` | Score below grade C |
| `PORTFOLIO_CONSTRAINT` | Qualified, but not selected under the one-position limit |
| `RISK_REJECTED` | Downstream risk engine refused the proposal (not produced here) |

---

## 5. Evidence codes (non-exhaustive)

Evidence codes name the *condition checked*, so a passing and a failing
evaluation of the same rule share one code with different outcomes:

`INDICATORS_AVAILABLE`, `SNAPSHOT_ELIGIBLE`, `M1_ANCHOR_MATCH`, `M5_ANCHOR_MATCH`,
`BREAKOUT_EVENT_CONFIRMED`, `PRIOR_BREAKOUT_CONFIRMED`, `TREND_CONTEXT_ESTABLISHED`,
`PULLBACK_TOUCHED_VALUE_ZONE`, `PULLBACK_PRESERVES_STRUCTURE`,
`CONFIRMATION_CANDLE_COMPLETED`, `CONFIRMATION_CANDLE_DIRECTIONAL`,
`CONFIRMATION_CANDLE_CLOSE_LOCATION`, `CONFIRMATION_CANDLE_OPPOSING_WICK`,
`ENTRY_NOT_EXTENDED`, `CANDLE_NOT_OVERSIZED`, `STOP_STRUCTURALLY_VALID`,
`TARGET_AVAILABLE`, `RANGE_VALID`, `RANGE_WIDTH_TRADABLE`,
`RANGE_NOT_BROKEN`, `BOUNDARY_REACHED`, `REJECTION_CANDLE_DIRECTION`,
`REJECTION_WICK_PRESENT`, `REJECTION_CLOSE_LOCATION`,
`BOUNDARY_NOT_PENETRATED`, `CONSOLIDATION_COMPRESSED`,
`CONSOLIDATION_AGE_SUFFICIENT`, `BREAKOUT_CLOSE_BEYOND_BOUNDARY`,
`BREAKOUT_BODY_SUFFICIENT`, `BREAKOUT_CANDLE_NOT_OVERSIZED`,
`PRIOR_BREAKOUT_CONFIRMED`, `RETEST_HELD_BOUNDARY`,
`SPREAD_TO_STOP_RATIO`, `SPREAD_TICKS_LIMIT`, `ATR_VALID`,
`ENTRY_CANDLE_NOT_OVERSIZED`, `REWARD_RISK_GEOMETRY`,
`NET_REWARD_RISK`, `GROSS_REWARD_RISK`.

---

## 6. Reading a trace

```python
from app.strategy.diagnostics import format_trace, scan_to_dict

for trace in result.traces:
    print(format_trace(trace))       # human readable
payload = scan_to_dict(result)       # JSON-safe, stable keys
```

A trace lists the strategy, its evidence in evaluation order, the codes that
failed at `MANDATORY` level, the resulting rejection reasons and free-form
notes. A NO_TRADE result always carries at least one reason: silence is never a
decision.

---

## 7. v1.0.1 event and validation codes

* `BREAKOUT_EVENT_CONFIRMED` — the immediate breakout candidate is attached to
  a deterministic `BEV_…` event reconstructed from completed M1 candles.
* `PRIOR_BREAKOUT_CONFIRMED` — the retest references an active event whose
  breakout candle precedes the current candle. An arbitrary earlier close
  beyond the boundary is no longer sufficient.
* `M1_ANCHOR_MISMATCH` / `M5_ANCHOR_MISMATCH` (adapter errors) — supplied
  candle identity differs from the snapshot's validated candle.
* `SNAPSHOT_NOT_STRATEGY_ELIGIBLE` / `SNAPSHOT_QUALITY_NOT_HEALTHY` (adapter
  errors) — the engine returns NO_TRADE with `DATA_NOT_ELIGIBLE` before any
  strategy is evaluated.
* Outcome validation codes: `OUTCOME_SYMBOL_MISMATCH`,
  `OUTCOME_TIMEFRAME_MISMATCH`, `OUTCOME_INCOMPLETE_CANDLE`,
  `OUTCOME_CANDLE_BEFORE_SIGNAL`, `OUTCOME_DUPLICATE_CANDLE`,
  `OUTCOME_OVERLAP_OR_UNSORTED`, `OUTCOME_TIMESTAMP_NOT_UTC`.
* Performance validation codes: `DUPLICATE_OUTCOME_IDENTITY`,
  `RESOLVED_OUTCOME_WITHOUT_TIMESTAMP`, `OUTCOME_TIMESTAMP_NOT_UTC`.
* `ESTIMATED_COST` reporting distinguishes the base midpoint round trip (one
  full spread) from 2x/3x stress scenarios.
