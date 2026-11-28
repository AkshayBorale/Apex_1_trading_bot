# APEX-1M Strategy Engine — Synthetic Candidate & Performance Report

> **LABEL: SYNTHETIC.** These numbers come from a deterministic generated price path. They are not broker history and must not be read as profitability.

## Scope

- Trading days: 25
- Instruments: BTCUSD, ETHUSD, XAUUSD
- Scans: 38325
- Strategy/config/scoring versions: 1.0.0 / apex-strategy-config-1.0.0 / quality-score-1.0.0

## Candidate frequency

| Metric | Value |
|---|---:|
| Discovered candidates | 126 |
| Qualified (A/B) candidates | 60 |
| Selected candidates | 56 |
| Average qualified / day | 2.4 |
| Median qualified / day | 2 |
| Min / max qualified per day | 0 / 7 |
| Days with zero qualified candidates | 5 (0.2) |

### By symbol

| Symbol | Candidates |
|---|---:|
| BTCUSD | 39 |
| ETHUSD | 50 |
| XAUUSD | 37 |

### By strategy

| Strategy | Candidates |
|---|---:|
| BREAKOUT | 21 |
| BREAKOUT_RETEST | 64 |
| MOMENTUM_CONTINUATION | 15 |
| RANGE_REVERSAL | 22 |
| TREND_CONTINUATION | 4 |

### By regime

| Regime | Candidates |
|---|---:|
| BREAKOUT_CONFIRMED | 97 |
| RANGE | 18 |
| TRANSITION | 4 |
| TREND_BEARISH | 4 |
| TREND_BULLISH | 3 |

### By grade

| Grade | Candidates |
|---|---:|
| A | 10 |
| B | 50 |
| C | 55 |
| REJECTED | 11 |

## Daily target analysis (3-4 candidates/day)

Average qualified candidates per day is **2.4**, so the synthetic sample stays below the 3-4/day research band across all three instruments. This is a property of synthetic data and cannot be used to claim the target is achievable on real history. The engine never lowers a threshold to reach the band.

## Performance (R units, spread charged on entry and exit)

| Metric | Value |
|---|---:|
| trades | 56 |
| resolved | 55 |
| unresolved | 1 |
| wins | 53 |
| losses | 2 |
| win_rate | 0.9636363636363636363636363636 |
| average_win_r | 2.843796049114183679072107253 |
| average_loss_r | -1.220899470899470899470899470 |
| expectancy_r | 2.695988939295505330761452463 |
| profit_factor | 61.72547134122812115550443849 |
| max_drawdown_r | 1.37037037037037037037037037 |
| max_consecutive_losses | 1 |

### Cost sensitivity

| Cost multiplier | Expectancy R | Trades |
|---|---:|---:|
| 0x | 2.842862088852435555914004333 | 56 |
| 1x | 2.695988939295505330761452463 | 56 |
| 2x | 2.549115789738575105608900595 | 56 |
| 3x | 2.402242640181644880456348732 | 56 |

## Rejection diagnostics (top reasons)

| Reason | Count |
|---|---:|
| QUALITY_BELOW_THRESHOLD | 36822 |
| REGIME_NOT_ELIGIBLE | 1497 |
| SPREAD_TOO_HIGH | 16 |
| PORTFOLIO_CONSTRAINT | 4 |

## Processing latency

- Mean: 2.877 ms per scan
- Median: 2.822 ms
- p95: 3.018 ms
- Max: 183.222 ms

## Limitations

- Synthetic price path, not broker history.
- No commission, swap or slippage data: only the bid/ask spread is charged.
- Tick volume proxy only; no exchange traded volume.
- Trades are tracked for 60 forward M1 candles; unresolved trades are reported.
- The high synthetic win rate is an artefact of a generator that trends cleanly after breakouts. It is not evidence of edge and must not be quoted as performance.
