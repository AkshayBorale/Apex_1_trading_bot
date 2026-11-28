# APEX-1M Trade Simulation Engine v1.0.2 — Architecture

**OFFLINE / SHADOW_SIM ONLY.** No broker, MT5, network, order or execution path.
No live or Demo trade was performed.

## 1. Position in the product

```
Market Data Engine (unchanged)
        │ validated snapshots / candles / SymbolMetadata
        ▼
Strategy Engine v1.0.1 (unchanged)
        │ StrategySignal (validated, immutable)
        ▼
Trade Simulation Engine v1.0.0
        │ + externally issued RiskApproval (labelled origin)
        │ + explicit BID/ASK/MID quote feed
        │ + explicit cost schedule
        ▼
Hypothetical trades · events · machine/Markdown reports
```

The simulator is measurement software. It never approves a trade, never
modifies a signal and never sends anything to a broker.

## 2. Modules

| Module | Responsibility |
|---|---|
| `app/simulation/enums.py` | Closed price-basis, data-basis, event, result, cost and rejection codes |
| `app/simulation/models.py` | `QuoteBar`, `Ohlc`, `RiskApproval`, `CostSchedule`, `SimulationConfig`, `SimulationEvent`, `SimulatedTrade`, `SimulationResult` |
| `app/simulation/costs.py` | Contract value, spread extraction, cost breakdown, stress R |
| `app/simulation/risk.py` | Approval identity/equity boundary; `FoundationRiskGate` disabled (no risk-engine or database access) |
| `app/simulation/engine.py` | Signal intake, deterministic lifecycle, portfolio gates, event log |
| `app/simulation/reporting.py` | Machine-readable summary, JSON writer, Markdown report |

No module reads `app.market_data.engine`, `app.strategy.engine` internals or the
database. The simulator imports only public models, public signals, protected
constants and the public risk function.

## 3. Inputs

1. `Sequence[StrategySignal]` — only v1.0.1 / `apex-strategy-config-1.0.1`
   SELECTED, A/B, HEALTHY, metadata-version-matched signals.
2. `Mapping[str, Sequence[QuoteBar]]` — completed M1 quote bars per canonical
   symbol; one consistent price basis per symbol; sorted, no duplicates or
   overlaps.
3. `Mapping[str, SymbolMetadata]` — validated broker metadata (contract size or
   tick economics, volume grid, currency, version). Nothing is invented by the
   simulator.
4. `Mapping[signal_id, RiskApproval]` — externally issued, approved
   `RiskDecision` with volume, equity, currency, source and issue time.
5. `initial_equity: Decimal` and an optional `CostSchedule`.
6. No clock, no environment, no network, no database.

## 4. Deterministic processing

Signals are sorted by `(evaluation_time, signal_id)`. Each signal is validated,
mapped to the first completed M1 bar at/after its evaluation time, checked
against portfolio/risk gates, then resolved bar by bar.

A signal is rejected (never repaired) for: malformed/unsupported signal,
duplicate identity, stale evaluation, unknown symbol, metadata mismatch, no
forward data, duplicate/overlapping feed, missing/rejected/stale risk approval,
stop risk above 0.5%, minimum-lot overflow, volume grid violation, missing
spread, spread/stop above 20%, reward/risk below 1:2, an existing position,
five entries in one UTC day, the 2% daily lock or the 30-minute cooldown.

The event log contains `EVT_` ids derived from sequence, signal, event type,
UTC timestamp, price and detail. Trade ids are `SIM_` digests. Events are
reported in timestamp order and every event id is unique.

## 5. Lifecycle

* Entry: first completed M1 bar at/after evaluation, at the executable open
  (ask for a long, bid for a short; MID if the feed is MID-only).
* Exits are evaluated from the following bar — no same-bar entry/exit
  lookahead. An open gap through stop/target resolves at that open.
* If stop and target are touched in one bar, the result is `STOP` (conservative
  OHLC ambiguity rule).
* Unfilled? Entry is immediate at the bar open; stale signals are rejected.
* Expiry: an open position exits at the executable open of the first bar at or
  after `max_holding_minutes` (default 240).
* End of feed with no exit: `OPEN`, marked with unrealised P&L/R; never counted
  as a win, loss, equity change or streak event.
* One simulated position at a time; a completed position cannot be reopened.

## 6. Portfolio accounting

* Equity starts at `initial_equity` and changes only on resolved trades, using
  fully adjusted P&L when every cost is available, otherwise spread-adjusted.
* 0.5% stop-based risk per trade (validated against current simulated equity),
  2% daily drawdown lock, one position, five entries per UTC day, three-loss
  30-minute cooldown. UTC calendar day is used because no broker calendar exists
  offline; this is disclosed.
* No martingale, grid, averaging down or recovery sizing.

## 7. Persistence

None. Simulation records must stay separate from live/broker tables, and the
Foundation schema is protected. Deterministic replay from identical inputs is
the restart mechanism and is tested; no database or migration was added.

## 8. Safety boundaries

`tools/trade_simulation_audit.py` scans the module for broker/network/order
imports, calls, tokens and system-clock reads. The existing bot, Magic 1001
baseline, Strategy Engine, Market Data Engine, risk engine and protected files
are untouched. G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED.
