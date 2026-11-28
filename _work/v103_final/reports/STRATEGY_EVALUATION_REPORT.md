# APEX-1M Strategy Engine — Synthetic Candidate & Performance Report

> **LABEL: SYNTHETIC.** These numbers come from a deterministic generated price path. They are not broker history and must not be read as profitability.

## Scope

- Trading days: 25
- Instruments: BTCUSD, ETHUSD, XAUUSD
- Scans: 38325
- Strategy/config/scoring versions: 1.0.1 / apex-strategy-config-1.0.1 / quality-score-1.0.0

## Candidate frequency

| Metric | Value |
|---|---:|
| Discovered candidates | 43 |
| Qualified (A/B) candidates | 13 |
| Selected candidates | 11 |
| Average qualified / day | 0.52 |
| Median qualified / day | 0 |
| Min / max qualified per day | 0 / 3 |
| Days with zero qualified candidates | 18 (0.72) |

### By symbol

| Symbol | Candidates |
|---|---:|
| BTCUSD | 8 |
| ETHUSD | 14 |
| XAUUSD | 21 |

### By strategy

| Strategy | Candidates |
|---|---:|
| BREAKOUT | 18 |
| BREAKOUT_RETEST | 2 |
| MOMENTUM_CONTINUATION | 13 |
| RANGE_REVERSAL | 5 |
| TREND_CONTINUATION | 5 |

### By regime

| Regime | Candidates |
|---|---:|
| BREAKOUT_CONFIRMED | 28 |
| RANGE | 5 |
| TREND_BEARISH | 5 |
| TREND_BULLISH | 5 |

### By grade

| Grade | Candidates |
|---|---:|
| A | 2 |
| B | 18 |
| C | 20 |
| REJECTED | 3 |

## Daily target analysis (3-4 candidates/day)

Average qualified candidates per day is **0.52**, so the synthetic sample stays below the 3-4/day research band across all three instruments. This is a property of synthetic data and cannot be used to claim the target is achievable on real history. The engine never lowers a threshold to reach the band.

## Performance (R units, midpoint half-spread on entry and exit)

| Metric | Value |
|---|---:|
| trades | 11 |
| resolved | 11 |
| unresolved | 0 |
| wins | 10 |
| losses | 1 |
| win_rate | 0.9090909090909090909090909091 |
| average_win_r | 2.934034571518314352945959887 |
| average_loss_r | -1.185185185185185185185185185 |
| expectancy_r | 2.559560048181632576752219426 |
| profit_factor | 24.75591669718577735298153655 |
| max_drawdown_r | 1.18518518518518518518518519 |
| max_consecutive_losses | 1 |

### Cost sensitivity

| Cost multiplier | Expectancy R | Trades |
|---|---:|---:|
| 0x | 2.629343451062819505005266267 | 11 |
| 1x | 2.559560048181632576752219426 | 11 |
| 2x | 2.489776645300445648499172584 | 11 |
| 3x | 2.419993242419258720246125742 | 11 |

## Rejection diagnostics (top reasons)

| Reason | Count |
|---|---:|
| QUALITY_BELOW_THRESHOLD | 36831 |
| REGIME_NOT_ELIGIBLE | 1497 |
| DUPLICATE_SIGNAL | 15 |
| SPREAD_TOO_HIGH | 4 |
| PORTFOLIO_CONSTRAINT | 2 |

## Processing latency

- Mean: 2.935 ms per scan
- Median: 2.856 ms
- p95: 3.126 ms
- Max: 185.961 ms

## Limitations

- Synthetic price path, not broker history.
- No commission, swap or slippage data: only the bid/ask spread is charged, half on entry and half on exit (one full spread round trip).
- Tick volume proxy only; no exchange traded volume.
- Trades are tracked for 60 forward M1 candles; unresolved trades are reported.
- The high synthetic win rate is an artefact of a generator that trends cleanly after breakouts. It is not evidence of edge and must not be quoted as performance.
