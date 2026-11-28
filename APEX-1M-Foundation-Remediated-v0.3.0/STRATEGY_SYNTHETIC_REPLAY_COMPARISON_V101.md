# APEX-1M Strategy Engine — Synthetic Replay Comparison v1.0.0 → v1.0.1

**LABEL: SYNTHETIC.** Both columns come from the same deterministic generated
price path (`tools/strategy_synthetic_replay.py --days 25`, 38,325 scans,
XAUUSD/BTCUSD/ETHUSD). They are not broker history and are not evidence of
profitability. No trading threshold was changed between the two runs.

Baselines are preserved in `reports/strategy_synthetic_replay_v100_baseline.json`
and `reports/STRATEGY_EVALUATION_REPORT_v100_BASELINE.md`.

---

## 1. Candidate frequency

| Metric | v1.0.0 | v1.0.1 | Change |
|---|---:|---:|---:|
| Trading days | 25 | 25 | — |
| Discovered candidates | 126 | 43 | −83 |
| Qualified (A/B) | 60 | 13 | −47 |
| Selected | 56 | 11 | −45 |
| Average qualified/day | 2.40 | 0.52 | −1.88 |
| Median qualified/day | 2 | 0 | −2 |
| Min / max qualified/day | 0 / 7 | 0 / 3 | — |
| Zero-qualified days | 5 | 18 | +13 |
| Zero-qualified share | 20% | 72% | +52 pp |

### By strategy (discovered)

| Strategy | v1.0.0 | v1.0.1 | Cause |
|---|---:|---:|---|
| BREAKOUT | 21 | 18 | Immediate breakout now also requires a deterministic confirmed event |
| BREAKOUT_RETEST | 64 | 2 | **STRAT-06**: an arbitrary earlier close beyond a boundary no longer validates a retest |
| MOMENTUM_CONTINUATION | 15 | 13 | Same thresholds; input regimes changed slightly |
| RANGE_REVERSAL | 22 | 5 | **STRAT-08**: clustered boundary visits no longer inflate range quality |
| TREND_CONTINUATION | 4 | 5 | Same thresholds; input regimes changed slightly |

### By regime (discovered)

| Regime | v1.0.0 | v1.0.1 |
|---|---:|---:|
| BREAKOUT_CONFIRMED | 97 | 28 |
| RANGE | 18 | 5 |
| TRANSITION | 4 | 0 |
| TREND_BEARISH | 4 | 5 |
| TREND_BULLISH | 3 | 5 |

### By grade (discovered)

| Grade | v1.0.0 | v1.0.1 |
|---|---:|---:|
| A | 10 | 2 |
| B | 50 | 18 |
| C | 55 | 20 |
| REJECTED | 11 | 3 |

---

## 2. Why the frequency fell

The fall is a direct consequence of the review fixes, not a strategy change:

1. **Breakout retest (64 → 2).** v1.0.0 searched backwards for *any* M1 close
   beyond the boundary plus buffer. Most such closes were continuation candles
   inside an already-extended move, not a confirmed breakout followed by a
   return. STRAT-06 now requires a valid consolidation, a qualifying
   confirmation candle (body, close location, opposing wick, extension), an
   active event and a genuine return that holds the boundary.
2. **Range reversal (22 → 5).** v1.0.0 counted each consecutive candle near a
   boundary as another touch, so a single cluster could satisfy
   `range_min_touches`. STRAT-08 counts one cluster as one visit and requires
   distinct visits.
3. **Breakout (21 → 18).** The immediate strategy belongs to the same event
   lifecycle and therefore inherits the stricter confirmed-event requirement.
4. Momentum and trend are unchanged; their small movement follows from the
   different candidate mix in the same scans.

v1.0.0's 2.4 qualified/day was therefore inflated by two defects the review
identified. The corrected engine produces **0.52/day** on this synthetic path.
The 3–4/day figure remains a research target and is **not demonstrated**; no
threshold, score weight or hard filter was lowered to recover it.

---

## 3. Performance (R units, base midpoint cost model)

| Metric | v1.0.0 | v1.0.1 |
|---|---:|---:|
| Trades | 56 | 11 |
| Resolved / unresolved | 55 / 1 | 11 / 0 |
| Wins / losses | 53 / 2 | 10 / 1 |
| Win rate | 96.4% | 90.9% |
| Average win R | 2.874 | 2.934 |
| Average loss R | −1.000 | −1.185 |
| Expectancy R | 2.696 | 2.560 |
| Profit factor | 61.73 | 24.76 |
| Max drawdown R | 1.370 | 1.185 |
| Max consecutive losses | 1 | 1 |
| Average reward/risk (gross) | 2.98 | 2.99 |

The earlier 96.4% / 2.70R / 61.7 profit-factor figures are **not** carried
forward as evidence. The trade population changed completely (56 → 11), so the
new figures are a different sample, not an improvement or degradation of the
same setups. The high win rate remains an artefact of a generator that trends
cleanly after breakouts.

---

## 4. Cost sensitivity (expectancy R)

| Spread multiplier | v1.0.0 | v1.0.1 |
|---|---:|---:|
| 0x | 2.843 | 2.629 |
| 1x (base) | 2.696 | 2.560 |
| 2x (stress) | 2.549 | 2.490 |
| 3x (stress) | 2.402 | 2.420 |

The base model changed from two full spreads per round trip to one full spread
(half on entry, half on exit). The level is therefore not directly comparable
across runs: the trade set and the charge both changed. Within v1.0.1 the
sensitivity is monotonic, and 2x/3x are labelled stress scenarios.

Commission, swap and realised slippage remain `UNAVAILABLE` and are never
invented.

---

## 5. Rejection diagnostics

| Reason | v1.0.0 | v1.0.1 |
|---|---:|---:|
| QUALITY_BELOW_THRESHOLD | 36,822 | 36,831 |
| REGIME_NOT_ELIGIBLE | 1,497 | 1,497 |
| DUPLICATE_SIGNAL | 0 | 15 |
| SPREAD_TOO_HIGH | 16 | 4 |
| PORTFOLIO_CONSTRAINT | 4 | 2 |

`DUPLICATE_SIGNAL` now appears because event-level identity suppresses
continuation candles of the same breakout episode (STRAT-07) and bounded
retention keeps that suppression deterministic.

---

## 6. Processing cost

| Metric | v1.0.0 | v1.0.1 |
|---|---:|---:|
| Scans | 38,325 | 38,325 |
| Mean | 2.877 ms | 2.94–3.01 ms (two runs) |
| Median | 2.822 ms | 2.86–2.90 ms |
| p95 | 3.018 ms | 3.13–3.27 ms |

The small increase is the cost of canonical context reconstruction, exact
anchor comparison, event reconstruction and clustered range visits on every
scan. Offline measurement only; real-time readiness is not claimed.

---

## 7. What this does and does not show

* It shows the corrected pipeline produces fewer, better-founded candidates and
  that the defects materially changed historical frequency statistics.
* It does not show edge, profitability or real-market frequency.
* It does not demonstrate the 3–4 qualified candidates/day research target.
* Re-running the same command twice produces identical candidate, event and
  signal identities and identical performance/frequency/rejection payloads;
  only `generated_at` and measured `latency_ms` differ (determinism check in
  `STRATEGY_TEST_REPORT.md`).
