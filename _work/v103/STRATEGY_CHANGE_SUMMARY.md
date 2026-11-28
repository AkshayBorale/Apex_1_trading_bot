# APEX-1M Strategy Engine — Change Summary (v1.0.0)

Date: 2026-11-26. Branch: `feature/market-data-engine-v1.0.0`.
No commit, no push, no merge was performed. Execution: SHADOW_SIM only.

---

## 1. Added

**Engine (`app/strategy/`, 30 modules)**

| Area | Files |
|---|---|
| Core | `__init__.py`, `enums.py`, `numeric.py`, `config.py`, `models.py`, `costs.py`, `market_adapter.py`, `engine.py`, `replay.py` |
| Indicators | `indicators/{ema,vwap,atr,rsi,adx,volume,candle_metrics,market_structure,builder,__init__}.py` |
| Regime | `regime/{volatility_detector,trend_detector,range_detector,breakout_detector,regime_detector,__init__}.py` |
| Strategies | `strategies/{base,trend_continuation,momentum_continuation,breakout,breakout_retest,range_reversal,__init__}.py` |
| Opportunity | `opportunity/{scanner,candidate_generator,candidate_ranker,deduplicator,watchlist,__init__}.py` |
| Filters | `filters/{base,data_quality,spread_filter,volatility_filter,candle_filter,structural_filter,reward_risk_filter,__init__}.py` |
| Signals | `signals/{signal_generator,signal_validator,signal_models,__init__}.py` |
| Diagnostics | `diagnostics/{decision_trace,rejection_reasons,__init__}.py` |
| Evaluation | `evaluation/{outcome_tracker,performance_metrics,strategy_report,__init__}.py` |

**Tests (`tests/strategy/`, 16 files)** — `support.py`, `helpers.py` and
`test_{indicators,regime_detection,trend_strategy,momentum_strategy,breakout_strategy,breakout_retest,range_strategy,opportunity_scanner,global_filters,signal_validation,deduplication,replay_determinism,multi_symbol,strategy_edge_cases,safety_boundaries}.py`.

**Tools** — `tools/strategy_probe.py` (developer probe of six synthetic
scenarios), `tools/strategy_synthetic_replay.py` (25-day synthetic frequency and
performance harness).

**Documentation** — `STRATEGY_ARCHITECTURE.md`, `STRATEGY_CONFIGURATION.md`,
`STRATEGY_API_INTEGRATION.md`, `STRATEGY_DECISION_CODES.md`,
`STRATEGY_TEST_REPORT.md`, `STRATEGY_CHANGE_SUMMARY.md`,
`reports/STRATEGY_EVALUATION_REPORT.md`,
`reports/strategy_synthetic_replay.json`, `STRATEGY_SHA256.txt`.

---

## 2. Modified

**None outside the new module.** The following protected files are byte-identical
to the recorded baseline (verified by
`tests/strategy/test_safety_boundaries.py`):

```
app/config.py
app/models.py
app/db.py
app/risk_engine.py
app/symbol_validator.py
app/market_data/__init__.py
app/market_data/clock.py
app/market_data/config.py
app/market_data/engine.py
app/market_data/models.py
app/market_data/providers.py
app/market_data/repository.py
app/market_data/validation.py
```

The baseline EA (`gold-agent` / `XM_Agent_Bridge`, Magic 1001) and every
existing bot file are untouched. APEX Magic remains 2002.

---

## 3. Deliberate design decisions

1. **One adapter, no engine change.** The Market Data Engine has no
   candle-history accessor, so `market_adapter.py` accepts caller-supplied
   series and enforces completeness and causality itself. Limitation documented
   rather than worked around by modifying Market Data internals.
2. **`target_r_multiple = 3.0` gross, 1:2 net.** The protected gate is net-aware.
   A 2R gross target cannot clear 1:2 net after spread; 3R gross is the
   provisional projection that can. The stop is never widened and no target is
   invented to pass.
3. **Neutral is not negative.** Momentum evidence is centred on a neutral
   reading, so a low ADX inside a range does not by itself disqualify a valid
   range reversal. Missing optional evidence is excluded and weights
   renormalised instead of scoring zero.
4. **Rejection candles are first-class.** The entry-candle component accepts a
   strong body *or* a strong directional wick, so range and retest setups are
   not judged by momentum-candle geometry.
5. **Breakout extension is measured against M5 ATR**, the same frame used for
   the stop and target, not against the local M1 ATR.

---

## 4. Known limitations (not hidden)

* No broker bid/ask history, commission, swap or slippage data exists offline:
  only spread is charged; the rest is reported `UNAVAILABLE`.
* Tick volume is a proxy, never exchange traded volume.
* The 3–4 candidates/day target is **not** confirmed. The 25-day synthetic run
  produced 2.4 qualified candidates/day (median 2, max 7, 20% zero days) on a
  deliberately regime-dense generated path; that number cannot be extrapolated
  to real history in either direction.
* The synthetic win rate (96%) is an artefact of a generator that trends
  cleanly after breakouts. It is not evidence of edge and must not be quoted as
  performance.
* Dedupe is per confirmation candle **and** per deterministic breakout event
  (v1.0.1). An ongoing move cannot re-arm a second immediate breakout
  candidate; retests remain independently eligible. Dedupe memory is bounded
  by evaluation-time retention and FIFO capacity.
* Strategy persistence (a separate versioned repository) is not implemented in
  this milestone; the models carry deterministic IDs ready for idempotent
  persistence.
* No ML. Phase B dataset preparation and Phase C model evaluation are out of
  scope by instruction.

---

## 5. v1.0.1 remediation (STRAT-01 … STRAT-13)

This section supersedes v1.0.0 statements where they differ. Versions are now
`1.0.1` / `apex-strategy-config-1.0.1` / `quality-score-1.0.0`. No trading
threshold, score weight or hard filter was changed.

**Changed modules**

| Module | Change |
|---|---|
| `market_adapter.py` | Exact full-field M1/M5 anchor comparison; canonical eligibility; no input sorting |
| `history_provider.py` | New isolated boundary; only place that reads `engine.m1`/`engine.m5` |
| `engine.py` | `canonical_context`; all entry points rebuild from validated inputs |
| `models.py` | `MarketSeries` duplicate/UTC checks; candidate source-quality and event fields; exact signal timestamp equality |
| `costs.py` | Midpoint half-spread base model; explicit stress multiplier |
| `signals/signal_generator.py`, `signal_validator.py` | Validated source quality, exact timestamp, full identity checks |
| `strategies/breakout_event.py` | New deterministic event lifecycle and confirmation rules |
| `strategies/breakout.py`, `breakout_retest.py` | Event-backed immediate and retest eligibility |
| `indicators/market_structure.py` | Clustered boundary visits |
| `indicators/vwap.py`, `config.py` | `UTC_CALENDAR_DAY`, elapsed 24-hour window |
| `opportunity/deduplicator.py` | Bounded retention, event identity, statistics |
| `evaluation/outcome_tracker.py` | Full forward-sequence validation |
| `evaluation/performance_metrics.py` | Validated chronological ordering |
| `evaluation/strategy_report.py` | Correct cost-model and chronology disclosure |
| `tools/strategy_documentation_audit.py` | New standalone audit |
| `tools/strategy_synthetic_replay.py` | Base round-trip cost and public canonical entry point |
| `tools/build_strategy_package.py` | v1.0.1 ZIP and `STRATEGY_V101_PACKAGE_SHA256.txt` |

**Tests added:** 124 (116 remediation + 8 audit). Full suite 634 passed;
strategy suite 282 passed. Protected hashes unchanged.

**Synthetic frequency:** qualified candidates fell from 2.40/day to 0.52/day
because retests without confirmed breakout events (64 → 2 candidates) and
inflated range touch counts (22 → 5 candidates) are corrected. The 3–4/day
research target is not demonstrated and was not pursued by tuning. See
`STRATEGY_SYNTHETIC_REPLAY_COMPARISON_V101.md`.
