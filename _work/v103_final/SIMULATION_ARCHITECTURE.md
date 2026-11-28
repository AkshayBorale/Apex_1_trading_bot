# APEX-1M Trade Simulation Engine v1.0.3 — Architecture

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
Trade Simulation Engine v1.0.3
        │ + externally issued RiskApproval (explicit origin)
        │ + explicit BID/ASK/MID quote feed
        │ + explicit cost schedule
        │ + optional trusted market calendar
        ▼
Hypothetical trades · events · machine/Markdown reports
```

The simulator is measurement software. It never approves a trade, never
modifies a signal and never sends anything to a broker.

## 2. Modules

| Module | Responsibility |
|---|---|
| `app/simulation/enums.py` | Closed price-basis, data-basis, event, result, cost and rejection codes |
| `app/simulation/models.py` | `QuoteBar`, `Ohlc`, `RiskApproval`, `CostSchedule`, `SimulationConfig`, `SimulationEvent`, `SimulatedTrade`, `SimulationResult`, `DataGap` |
| `app/simulation/market_calendar.py` | Trusted `MarketCalendar` protocol, coverage and closure validation; no calendar is invented |
| `app/simulation/costs.py` | Contract value, spread extraction, cost breakdown, stress R |
| `app/simulation/risk.py` | Approval identity/equity boundary; `FoundationRiskGate` disabled (no risk-engine or database access) |
| `app/simulation/engine.py` | Signal intake, deterministic lifecycle, portfolio gates, event log |
| `app/simulation/reporting.py` | Machine-readable summary, JSON writer, Markdown report |

No module reads `app.market_data.engine`, `app.strategy.engine` internals or the
database. The simulator imports only public models, public signals and protected
constants; it never imports the operational risk engine or `app.db`.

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
5. `initial_equity: Decimal`, an optional `CostSchedule`, and an optional trusted
   `MarketCalendar`. If no calendar is injected, missing M1 intervals are
   classified conservatively and are never assumed to be a market closure.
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
* Missing M1 interval: `DATA_GAP`, marked with the last valid pre-gap price and
  unrealised P&L/R; no exit, stop, target, realised P&L or equity change is
  fabricated. The position remains unresolved and retains the one-position slot.
* One simulated position at a time; a completed position cannot be reopened.

### 5.1 M1 data gaps

`_resolve` tracks the latest chronologically accepted pre-gap bar and returns it
as the last valid observation. It never returns the first post-gap candle and
never falls back to the entry bar when later valid bars exist. The execution
layer uses an explicit `observation_bar`; the old `exit_bar or entry_bar`
fallback is gone.

Each gap carries a `DataGap` with the last valid OHLC/provenance, expected next
timestamp, first post-gap timestamp and bar (evidence only), missing interval
and candle count, duration, detection time, source and classification. The
classification is `INTERNAL_DATA_GAP`, `KNOWN_MARKET_CLOSURE` (only with
injected trusted calendar metadata), `INCOMPLETE_FUTURE_COVERAGE` (dataset ends
before the horizon) or `UNKNOWN_INTERVAL` (calendar absent, incomplete or
raising). A closure is never invented or assumed. `detect_gaps(bars, calendar)`
exposes every internal gap as evidence and never resolves a trade.

The unresolved trade keeps `exit_time = None`, `exit_price = None`, zero
realised P&L and unchanged realised equity. It is excluded from resolved
win/loss, expectancy, profit factor, drawdown and streak metrics. No post-gap
price resolves it; closure-aware recovery would be a new policy and is not
implemented.

## 6. Portfolio accounting

* Equity starts at `initial_equity` and changes only on resolved trades, using
  fully adjusted P&L when every cost is available, otherwise spread-adjusted.
* 0.5% stop-based risk per trade (validated against current simulated equity),
  2% daily drawdown lock, one position, five entries per UTC day, three-loss
  30-minute cooldown. UTC calendar day is used because no broker calendar exists
  offline; this is disclosed.
* Unresolved (`OPEN`/`DATA_GAP`) trades never change realised equity and never
  count as a completed win or loss. They retain the one-position slot and block
  later entries.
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
