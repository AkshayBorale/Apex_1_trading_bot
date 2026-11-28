# APEX-1M Strategy Engine — Architecture (v1.0.1)

**Status:** offline / SHADOW_SIM only. G1 BLOCKED. Phase 2.3 NOT AUTHORIZED.
No broker connectivity, no order execution, no live or demo trading.

---

## 1. Purpose and boundaries

The Strategy Engine converts validated Market Data Engine snapshots into
*explanations of opportunity*: regime, independent strategy evaluations,
candidates, quality scores, structured rejection reasons, and — only for a
selected A/B candidate — an immutable `StrategySignal` proposal.

It does **not** approve, size or execute anything. Capital protection
(0.5% risk, 2.0% daily drawdown, 1 concurrent position, 5 trades/day,
3-loss breaker with 30-minute cooldown, spread/stop ≤ 20%, minimum-lot
overflow rejection, no martingale/grid) remains owned by `app/config.py` and
`app/risk_engine.py`, which this module only mirrors read-only.

The engine is equally able to produce NO_TRADE with reasons. It never
manufactures a signal to hit a frequency target.

---

## 2. Package layout

```text
app/strategy/
  __init__.py            public surface (engine, models, config)
  enums.py               Regime, Direction, StrategyType, RejectionReason, ...
  numeric.py             Decimal helpers (clamp, median, safe_div, quantise)
  config.py              SymbolProfile, ScoringWeights, StrategyConfig, eligibility
  models.py              Evidence, DecisionTrace, IndicatorSnapshot, MarketSeries,
                         StrategyContext, Candidate, StrategySignal, ScanResult
  costs.py               spread-only cost estimate + net-aware reward/risk helpers
  market_adapter.py      read-only adapter: MarketSnapshot + series -> StrategyContext
  engine.py              StrategyEngine (single instrument / market-wide evaluation)
  replay.py              ReplayFrame, run_replay, run_portfolio_replay, replay_market_data

  indicators/            ema, vwap, atr, rsi, adx, volume, candle_metrics,
                         market_structure, builder
  regime/                volatility_detector, trend_detector, range_detector,
                         breakout_detector, regime_detector
  strategies/            base + trend_continuation, momentum_continuation,
                         breakout, breakout_retest, range_reversal, registry
  opportunity/           scanner, candidate_generator, candidate_ranker,
                         deduplicator, watchlist
  filters/               data_quality, spread_filter, volatility_filter,
                         candle_filter, structural_filter, reward_risk_filter
  signals/               signal_generator, signal_validator, signal_models
  diagnostics/           decision_trace, rejection_reasons
  evaluation/            outcome_tracker, performance_metrics, strategy_report
```

---

## 3. Processing pipeline

```text
MarketSnapshot (HEALTHY, strategy_eligible)
        │
        ├─ history_provider: isolated completed-candle access (no engine internals elsewhere)
        ├─ market_adapter: exact M1/M5 anchor identity + complete candles only
        ▼
canonical StrategyContext (authoritative profile, recalculated indicators/regime)
        │
        ▼
MarketSeries M1 / M5  ──► indicators (Decimal, causal)
        │
        ▼
M5 regime detection (independent of any entry strategy)
        │
        ▼
regime eligibility  ──►  every eligible strategy evaluated independently
        │
        ▼
StrategyDraft (entry/stop/target on the tick grid)
        │
        ▼
global hard filters (data, spread 20%, volatility, candle, structure, net RR)
        │
        ▼
quality scoring (7 weighted components, missing evidence renormalised)
        │
        ▼
dedupe (candidate key + geometry + breakout event identity) → conflict resolution
        │
        ▼
ranking → at most one SELECTED candidate per portfolio instant
        │
        ▼
DecisionTrace for every strategy, candidate and NO_TRADE reason
```

A strategy that fails returns a fully populated `StrategyEvaluation` with
evidence and reasons. It never throws the scan away, and it never prevents
another strategy from evaluating the same snapshot.

---

## 4. Regime precedence

Evaluated once per snapshot from M5 (with M1 used only for breakout
confirmation). Order of decision, first match wins:

1. `UNKNOWN` — insufficient completed history or missing ATR/EMA.
2. `HIGH_VOLATILITY` — volatility `ABNORMAL` **without** a confirmed expansion
   candle (unconfirmed shock defaults to no-trade).
3. `BREAKOUT_CONFIRMED` — completed M1 close beyond the M5 boundary + buffer.
4. `TREND_BULLISH` / `TREND_BEARISH` — directional EMA relationship, slope,
   structure and VWAP agreement **plus** EMA separation ≥
   `ema_separation_trend_atr`. A flat EMA structure is never called a trend.
5. `BREAKOUT_SETUP` — valid, compressed consolidation with no confirmation yet.
6. `RANGE` — valid boundaries (width inside the per-symbol ATR band, minimum
   boundary touches) and no strong trend with structural support.
7. `LOW_VOLATILITY` — no trend/range/breakout and volatility classified low.
8. `TRANSITION` — ambiguous; eligibility deliberately reduced.

`HIGH_VOLATILITY` and `UNKNOWN` are never tradable. `TRANSITION` and
`LOW_VOLATILITY` expose a reduced strategy set only
(`REGIME_STRATEGY_ELIGIBILITY` in `config.py`).

Strategy eligibility per regime:

| Regime | Eligible strategies |
|---|---|
| TREND_BULLISH / TREND_BEARISH | trend, momentum, breakout, breakout-retest |
| RANGE | range reversal, breakout, breakout-retest |
| BREAKOUT_SETUP | breakout, breakout-retest |
| BREAKOUT_CONFIRMED | breakout, breakout-retest, momentum |
| LOW_VOLATILITY | breakout, range reversal |
| TRANSITION | breakout-retest, range reversal |
| HIGH_VOLATILITY / UNKNOWN | none |

---

## 5. Timeframes and candle integrity

* M5: trend, regime, EMA20/50, VWAP, ATR, ADX, structure, ranges, compression.
* M1: entry timing, confirmation, pullback/breakout/retest/rejection candles,
  volume participation, structural stop reference.
* Every indicator and every strategy reads completed candles whose
  `end_time <= evaluation_time`. `MarketSeries` rejects incomplete, future,
  unsorted or duplicate candles; swings carry a `confirm_index` so a swing only
  becomes visible after its confirmation candles have closed.
* No 15m/1h alignment is required anywhere. No indicator is a universal gate.

---

## 6. Determinism

* All prices and ratios are `Decimal`; no float arithmetic in decision paths.
* No system clock: evaluation time is always supplied by the caller/replay.
* Identifiers are SHA-256 digests of deterministic identity fields
  (`CAND_…`, `SIG_…`, `BEV_…`).
* Dedupe state is per-snapshot-candle and per breakout event, so replaying the
  same candle cannot emit a second signal.
* Dedupe memory is bounded by evaluation-time retention and FIFO capacity; no
  system clock is consulted.
* `python3 tools/strategy_synthetic_replay.py` re-runs byte-identically for the
  same inputs and versions (`1.0.1` / `apex-strategy-config-1.0.1` /
  `quality-score-1.0.0`).

---

## 7. Cost model

Only the validated bid/ask spread is real in this environment. Because entries
and exits are referenced at the midpoint, the base round-trip cost is **one
full spread**: half is charged on entry and half on exit. A 2x or 3x spread
multiplier is an explicit stress scenario, never the base model. Commission,
swap and slippage are reported as `UNAVAILABLE` and never invented. The net
reward/risk gate is `profile.min_reward_risk = 2.0`, applied to net-of-cost
reward divided by risk-plus-entry-cost; `target_r_multiple = 3.0` gross is the
provisional projection that still clears 1:2 net after spread.

---

## 8. Measured processing cost

See `reports/STRATEGY_EVALUATION_REPORT.md` for the current 25-day synthetic
measurement (mean, median, p95 per scan). This is offline measurement only;
real-time readiness is not claimed.

---

## 9. v1.0.1 remediation changes

| Finding | Architecture change |
|---|---|
| STRAT-01 | `build_context` compares every identity field of the last M1/M5 candle with `snapshot.m1`/`snapshot.m5`; timestamps alone are insufficient |
| STRAT-02 | `StrategyEngine.canonical_context` rebuilds from snapshot + validated series with the configured profile; caller indicators/regime/profile/metadata are ignored |
| STRAT-03 | Outcome tracker validates the entire forward M1 sequence (symbol, timeframe, completeness, UTC, order, duplicates, no pre-entry candle) |
| STRAT-04 | Midpoint half-spread on each leg, one full spread round trip; 2x/3x are labelled stress |
| STRAT-05 | Signals require `evaluation_time == source_snapshot_timestamp` and a validated HEALTHY source |
| STRAT-06 | Breakout retest requires a previously confirmed breakout event, not an arbitrary earlier close |
| STRAT-07 | Deterministic `BEV_…` event identity: one immediate candidate per breakout episode; retest stays independent |
| STRAT-08 | Range touches are clustered visits; consecutive boundary candles count once |
| STRAT-09 | Performance statistics sort resolved outcomes by `(resolved_at, signal_id)`; unresolved excluded from equity/streaks |
| STRAT-10 | Dedupe stores are bounded by evaluation-time retention and FIFO capacity |
| STRAT-11 | XAUUSD VWAP policy renamed `UTC_CALENDAR_DAY`; crypto uses true elapsed 24-hour windows |
| STRAT-12 | All engine mapping access is confined to `app/strategy/history_provider.py` |
| STRAT-13 | `tools/strategy_documentation_audit.py` audits only the standalone package |

`OpportunityScanner` remains the single place where independently eligible
strategies are evaluated; none of the remediation added a universal gate.
