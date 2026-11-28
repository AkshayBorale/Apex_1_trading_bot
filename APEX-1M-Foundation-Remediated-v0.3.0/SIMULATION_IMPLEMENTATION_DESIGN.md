# Trade Simulation Engine v1.0.1 — Implementation Design

Status: design produced after inspecting Strategy Engine v1.0.1 and Foundation
v0.3.0. Offline / SHADOW_SIM only.

## 1. Consumed public interfaces (no private engine access)

| Interface | Source | Use |
|---|---|---|
| `StrategySignal` | `app.strategy.models` | Only accepted signal type; identity, version, snapshot provenance, geometry |
| `SymbolMetadata` | `app.market_data.models` | Contract size / tick economics, volume grid, currency, metadata version |
| `RiskDecision` | `app.models` | Authoritative approval result consumed per signal; the simulator never creates approvals |
| `ApprovalOrigin` / `RiskApproval` | `app.simulation` | Externally issued approval; identity and equity snapshot verified, origin recorded. The risk engine is **not** consumed (v1.0.1) |
| Protected limits | `app.config` | 0.5% risk, 2% daily lock, 1 position, 5 trades/day, 3-loss breaker, 20% spread/stop, 1:2 RR |
| `MarketCandle` | `app.market_data.models` | Optional conversion to a MID-only simulation bar |

Not consumed: Market Data Engine internals, Strategy Engine internals, database
schema, broker/MT5 modules. `StrategySignal` has no volume or execution side;
those must come from the approval and the quote feed. No broker contract
specification is invented.

## 2. Data model

* `QuoteBar` — one completed M1 bar with explicit `bid`, `ask` or `mid` OHLC.
  `BID_ASK` data executes long entry at ask / exit at bid and short entry at bid
  / exit at ask. `MID_ONLY` data is labelled approximate and charged an explicit
  observed spread; midpoint is never described as executable bid/ask.
* `RiskApproval` — signal id + authoritative `RiskDecision` + step-aligned
  volume + equity + currency + source + approval time. Missing, stale,
  unapproved or over-budget approvals reject the simulated trade.
* `CostSchedule` — spread, commission, swap and slippage with explicit
  availability. Unavailable costs are `None`, never assumed zero.
* `SimulationConfig` — mirrors the protected constants; constructor rejects any
  attempt to change them. Only research horizons (entry expiry, max holding)
  are configurable.

## 3. Deterministic lifecycle

```
signals sorted by (evaluation_time, signal_id)
  -> validate identity/version/geometry/dedupe/staleness
  -> next completed M1 bar at/after evaluation (else expire)
  -> portfolio gates: one position, 5/day, 2% daily lock, 3-loss 30-min cooldown
  -> risk approval + metadata sizing + 20% spread guard + 1:2 RR
  -> entry at executable open of that bar
  -> exits from the following bar only (no entry-bar lookahead)
  -> stop / target / expiry / end-of-data
  -> costs, R, equity, streak
```

If stop and target are both touched in one bar, the result is `STOP` (both), per
the conservative OHLC rule. Gap through a level resolves at the executable open.

All events carry a deterministic `EVT_` id, sequence, signal id, symbol, UTC
timestamp, type, price, price basis and provenance. Trade ids are deterministic
`SIM_` hashes. Duplicate signal IDs, duplicate exits and re-entry after a
completed trade are structurally impossible.

## 4. Risk and capital protection

The simulator never approves a trade. It **requires** an approved
`RiskDecision` with `intent_id`, a positive risk percentage no greater than
0.5%, a step-aligned volume, and a stop-based risk amount within 0.5% of current
simulated equity. `FoundationRiskGate` calls the public
`evaluate_risk_proposal` for callers that have the full broker context; absent
context or a rejection means the simulated trade is rejected.

Simulation-only accounting then enforces one concurrent position, five entries
per UTC day (no broker calendar exists offline; disclosed), 2% daily drawdown
lock, three-loss 30-minute cooldown, 20% spread-to-stop guard and 1:2 minimum
reward/risk. These do not grant execution authority and do not modify the risk
engine.

## 5. Costs and reporting

Separate tiers: gross, spread-adjusted, fully cost-adjusted (only when spread,
commission, swap and slippage are all available). 1x is the base; 2x/3x are
stress scenarios and are reported separately. Equity uses the spread-adjusted
tier because spread is required for entry; fully adjusted P&L is reported only
when complete.

Machine-readable JSON and Markdown report: signals, rejections, entries,
resolved/unresolved, wins/losses, net P&L, R, expectancy, profit factor, max
drawdown, consecutive losses, averages, and breakdowns by symbol, strategy,
regime, grade and cost sensitivity.

## 6. Persistence

No persistence is introduced. Simulation records must not share live/broker
tables, and the Foundation schema is protected. Deterministic replay from the
same signals, bars and approvals reproduces the same result; this is tested.

## 7. Package

New code only in `app/simulation/`, `tests/simulation/`, new simulation tools,
docs and reports. No upstream file is modified. A standalone ZIP includes the
Foundation/Strategy code required by imports, and a protected-hash comparison
plus offline static audit are delivered.
