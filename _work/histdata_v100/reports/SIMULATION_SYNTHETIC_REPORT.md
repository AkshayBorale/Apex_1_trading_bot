# Trade Simulation Report

**LABEL: SYNTHETIC / HYPOTHETICAL.** Simulated outcomes are not evidence of profitability,
production readiness or live/demo performance.

- Result digest: `85f96611d97136642cc9593055978b9ec297f92732c7e34dcc29e4f5bdcbbd43`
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

- SIG_SYN_fd46a8f7c385fa8bb0542ca8 ETHUSD: unrealised -0.0050 (-0.05 R) at 2999.75
