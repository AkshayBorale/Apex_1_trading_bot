# APEX-1M Strategy Engine — Configuration (v1.0.1)

**Every numeric value in this document is PROVISIONAL.** None has been validated
on broker history. They are transparent starting points for independent review,
not optimised parameters.

Configuration lives in `app/strategy/config.py` and is immutable at runtime:
`SymbolProfile` and `StrategyConfig` are frozen dataclasses validated in
`__post_init__`.

---

## 1. StrategyConfig

| Field | Default | Meaning |
|---|---|---|
| `profiles` | `DEFAULT_PROFILES` | Immutable mapping `symbol -> SymbolProfile` |
| `weights` | `ScoringWeights()` | Quality-score weights (see §3) |
| `max_concurrent_positions` | `1` | Mirrors the protected limit; cannot be changed |
| `max_candidates_per_symbol` | `5` | Per-scan diagnostic cap |
| `strategy_version` | `1.0.0` | Stamped on every candidate and signal |
| `config_version` | `apex-strategy-config-1.0.0` | Configuration identity |
| `scoring_version` | `quality-score-1.0.0` | Scoring identity |
| `require_completed_candles` | `True` | Cannot be disabled |
| `watchlist_capacity` | `32` | Bounded watchlist |

`StrategyConfig(max_concurrent_positions=2)` raises `ValueError`: the engine
cannot widen the protected concurrency limit.

Contract size, tick size/value, lot bounds, digits and account currency are
**never** configured here; they come from the validated `SymbolMetadata`.

---

## 2. Per-instrument profiles

| Field | XAUUSD | BTCUSD | ETHUSD |
|---|---:|---:|---:|
| enabled strategies | all five | all five | all five |
| `vwap_policy` | `UTC_CALENDAR_DAY` | `ROLLING_24H` | `ROLLING_24H` |
| `vwap_rolling_bars` | 240 | 480 | 480 |
| `spread_limit_ticks` | 40 | 60 | 60 |
| `volume_basis` | `TICK_VOLUME_PROXY` | `TICK_VOLUME_PROXY` | `TICK_VOLUME_PROXY` |
| `range_min_width_atr` | 1.50 | 1.80 | 1.80 |
| `range_max_width_atr` | 6.00 | 7.00 | 7.00 |
| `consolidation_max_width_atr` | 2.20 | 2.20 | 2.20 |
| `breakout_buffer_atr` | 0.15 | 0.15 | 0.15 |
| `min_reward_risk` | 2.00 | 2.00 | 2.00 |
| `target_r_multiple` | 3.00 | 3.00 | 3.00 |
| `atr_high_multiple` | 2.50 | 2.50 | 2.50 |
| `atr_low_multiple` | 0.60 | 0.60 | 0.60 |

Rationale for the differences: XAUUSD uses an explicit **UTC calendar-day**
reset (`UTC_CALENDAR_DAY`) because the project has no authoritative venue
session timezone or opening time to implement; that is not the same as a
broker trading session. Crypto is 24/7, so the VWAP window is a true elapsed
rolling 24 hours and the tick budget is wider. Nothing else is
symbol-specialised — every other threshold is shared and provisional.

`volume_basis = TICK_VOLUME_PROXY` records that XM provides tick volume, not
exchange traded volume. Any VWAP computed from it is labelled
`TICK_VOLUME_PROXY_VWAP` and must never be described as traded-volume VWAP.

---

## 3. Quality scoring

`ScoringWeights` (sum exactly 1.00, enforced):

| Component | Weight |
|---|---:|
| structure | 0.20 |
| regime | 0.20 |
| entry | 0.20 |
| momentum | 0.15 |
| volume | 0.10 |
| volatility | 0.10 |
| reward_risk | 0.05 |

Grades: **A ≥ 85**, **B ≥ 75**, **C ≥ 60**, otherwise `REJECTED`.
A and B may be selected; C stays on the watchlist; below C is rejected.

Rules that make the score honest:

* A component whose evidence is missing is **excluded** and the remaining
  weights are renormalised — missing data never earns points.
* Scores are quality evidence, not probabilities. 90/100 is not "90% chance".
* A hard-filter failure forces `REJECTED` regardless of score.
* `momentum` measures deviation from a neutral reading: low ADX in a range is
  neutral (0.5), not negative, so a structurally valid range reversal is not
  penalised for the absence of a trend.
* `entry` accepts either a strong body (momentum candle) or a strong
  directional wick (rejection candle), because both are valid confirmations.

---

## 4. Strategy thresholds

| Group | Field | Default |
|---|---|---:|
| Trend | `ema_fast_period` / `ema_slow_period` | 20 / 50 |
| | `ema_separation_trend_atr` | 0.35 |
| | `pullback_zone_atr` | 0.65 |
| | `max_entry_extension_atr` | 1.50 |
| Momentum | `momentum_min_body_ratio` | 0.60 |
| | `momentum_min_close_location` | 0.70 |
| | `momentum_max_opposing_wick_ratio` | 0.35 |
| | `momentum_max_extension_atr` | 2.50 |
| Breakout | `breakout_min_body_ratio` | 0.55 |
| | `breakout_min_close_location` | 0.65 |
| | `breakout_max_opposing_wick_ratio` | 0.45 |
| | `max_breakout_candle_atr` (vs M5 ATR) | 4.00 |
| Retest | `retest_tolerance_atr` | 0.40 |
| | `retest_lookback` | 24 |
| Range | `range_lookback` | 24 |
| | `range_min_touches` | 2 |
| | `range_tolerance_atr` | 0.30 |
| Stops | `stop_buffer_atr` | 0.15 |
| | `min_stop_atr` / `max_stop_atr` | 0.20 / 3.00 |
| History | `min_history_m1` / `min_history_m5` | 60 / 30 |
| Expiry | `signal_expiry_minutes` | 15 |
| | `watchlist_setup_expiry_minutes` | 30 |

---

## 5. Changing configuration

1. Edit `app/strategy/config.py` only (never `app/config.py`).
2. Bump `config_version` when any threshold changes, so historical candidates
   remain attributable to the configuration that produced them.
3. Re-run `python3 -m pytest tests/ -q` and
   `python3 tools/strategy_synthetic_replay.py --days 25`.
4. Expect frequency to move. Do **not** lower `min_reward_risk`, the spread
   guard or any hard filter to reach 3–4 candidates/day. Frequency is an
   outcome of quality, not a tuning target.

---

## 6. v1.0.1 configuration notes

* Versions are `1.0.1` / `apex-strategy-config-1.0.1` / `quality-score-1.0.0`.
  Scoring weights, grades and every strategy threshold are unchanged from
  v1.0.0; this remediation did not tune trading parameters.
* `VWAP_POLICIES = ("UTC_CALENDAR_DAY", "ROLLING_24H", "ROLLING_BARS")`.
  `VWAP_POLICY_STATUS` records that the calendar-day reset is not a venue
  session.
* Cost estimation uses the midpoint base model: half the observed spread on
  entry plus half on exit (one full spread round trip). `estimate_cost(ctx,
  spread_multiplier)` accepts 2x/3x only as explicit stress scenarios, and the
  report label says so.
* Deduplicator defaults are documented constants: `DEFAULT_MAX_ENTRIES`,
  `DEFAULT_MAX_EVENTS`, `DEFAULT_RETENTION_MINUTES`,
  `DEFAULT_EVENT_RETENTION_MINUTES`. Retention is measured on evaluation time,
  not the system clock.
* Capital-protection values remain imported from `app/config.py` and are not
  configurable here.
