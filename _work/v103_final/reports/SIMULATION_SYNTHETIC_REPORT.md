# Trade Simulation Report

**LABEL: SYNTHETIC / HYPOTHETICAL.** Simulated outcomes are not evidence of profitability,
production readiness or live/demo performance.

- Result digest: `60b7049ad912a706165daf29f502ac897c629c5e1a574a3a8c99b9cc6ff96bf1`
- Signals received: 6
- Rejected: 1 ({'DUPLICATE_SIGNAL': 1})
- Entries: 5 · resolved: 4 · unresolved: 1
- Wins / losses / breakeven: 2 / 2 / 0
- Win rate: 0.5
- Equity: 10000 → 10018.4000 (SPREAD_ADJUSTED)

## Cost tiers

| Tier | Net P&L | Expectancy R | Profit factor |
|---|---:|---:|---:|
| Gross | 18.7050 | 0.53625 | 2.128947368421052631578947368 |
| Spread-adjusted | 18.4000 | 0.5 | 2 |
| Fully adjusted | None | None | — |

Fully adjusted available: **False**. UNAVAILABLE: gross and spread-adjusted only; commission, swap and slippage must all be supplied before fully cost-adjusted results exist

## Risk and path

- Max drawdown: 2 R
- Max consecutive losses: 2
- Average reward/risk: 2
- MID-only approximate trades: 0

## Cost sensitivity (expectancy R)

| Spread multiplier | Expectancy R |
|---|---:|
| 1x (base) | 0.5 |
| 2x (stress) | 0.46375 |
| 3x (stress) | 0.4275 |

## Trade R-multiples

| Symbol | Strategy | Result | Gross R | Spread R | Fully R | Bars |
|---|---|---|---:|---:|---:|---:|
| XAUUSD | BREAKOUT | TARGET | 2.02 | 2 | UNAVAILABLE | 1 |
| BTCUSD | TREND_CONTINUATION | STOP | -0.95 | -1 | UNAVAILABLE | 1 |
| BTCUSD | MOMENTUM_CONTINUATION | STOP | -0.95 | -1 | UNAVAILABLE | 1 |
| ETHUSD | RANGE_REVERSAL | TARGET | 2.025 | 2 | UNAVAILABLE | 1 |
| ETHUSD | RANGE_REVERSAL | OPEN (unrealised -0.05 R) | — | — | — | 119 |

## By symbol

| Symbol | Trades | Wins | Losses | Net R | Expectancy R |
|---|---:|---:|---:|---:|---:|
| BTCUSD | 2 | 0 | 2 | -2 | -1 |
| ETHUSD | 1 | 1 | 0 | 2 | 2 |
| XAUUSD | 1 | 1 | 0 | 2 | 2 |

## By strategy

| Strategy | Trades | Wins | Losses | Net R | Expectancy R |
|---|---:|---:|---:|---:|---:|
| BREAKOUT | 1 | 1 | 0 | 2 | 2 |
| MOMENTUM_CONTINUATION | 1 | 0 | 1 | -1 | -1 |
| RANGE_REVERSAL | 1 | 1 | 0 | 2 | 2 |
| TREND_CONTINUATION | 1 | 0 | 1 | -1 | -1 |

## By regime

| Regime | Trades | Wins | Losses | Net R |
|---|---:|---:|---:|---:|
| BREAKOUT_CONFIRMED | 2 | 1 | 1 | 1 |
| RANGE | 1 | 1 | 0 | 2 |
| TREND_BULLISH | 1 | 0 | 1 | -1 |

## By grade

| Grade | Trades | Wins | Losses | Net R |
|---|---:|---:|---:|---:|
| A | 1 | 1 | 0 | 2 |
| B | 3 | 1 | 2 | 0 |

## Cost availability

`{"commission": "UNAVAILABLE", "slippage": "UNAVAILABLE", "sources": {"commission": "UNAVAILABLE", "mid_spread": "UNAVAILABLE", "slippage": "UNAVAILABLE", "swap": "UNAVAILABLE"}, "spread": "CONDITIONAL_BID_ASK", "swap": "UNAVAILABLE"}`

## Unresolved positions

Unresolved trades are excluded from win/loss, expectancy,
profit factor, drawdown, equity and streak statistics.

- SIG_SYN_fd46a8f7c385fa8bb0542ca8 ETHUSD: OPEN [INCOMPLETE_FUTURE_COVERAGE] the available dataset ends before the configured outcome horizon is complete; no post-gap price resolves the trade
  last valid candle 2026-01-06T15:59:00+00:00 at 2999.75 (unrealised -0.0050 / -0.05 R); expected next 2026-01-06T16:00:00+00:00; first post-gap None; missing None M1 candles
