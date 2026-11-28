# Trade Simulation Engine v1.0.3 — API and Interface

Offline only. Public imports come from `app.simulation`.

## 1. Minimal example

```python
from decimal import Decimal
from app.simulation import (
    CostSchedule, QuoteBar, RiskApproval, SimulationConfig, TradeSimulationEngine,
)

engine = TradeSimulationEngine(SimulationConfig())
result = engine.run(
    signals,                    # Sequence[StrategySignal]
    bars_by_symbol,             # {"XAUUSD": (QuoteBar(...), ...)}
    metadata_by_symbol,         # {"XAUUSD": SymbolMetadata(...)}
    approvals,                  # {"SIG_...": RiskApproval(...)}
    initial_equity=Decimal("10000"),
    cost_schedule=CostSchedule(),   # observed BID/ASK spread; other costs UNAVAILABLE
    market_calendar=None,           # optional trusted calendar; never invented
)
```

`simulate` is an alias of `run`. The engine is re-entrant: every call resets its
state and returns an immutable `SimulationResult`.

## 2. Inputs

### StrategySignal
The only accepted signal type. The simulator requires:

* `strategy_version == "1.0.1"`;
* `config_version == "apex-strategy-config-1.0.1"`;
* `status == SELECTED`, grade A/B, source quality `HEALTHY`;
* `metadata_version` equal to the supplied `SymbolMetadata.version`;
* finite geometry `stop < entry < target` (BUY) or `target < entry < stop` (SELL);
* reward/risk at least 2.0.

A caller cannot supply a weaker profile or altered prices: the signal is
immutable and validated by its constructor before the simulator sees it.

### QuoteBar
One completed M1 bar with `bid` + `ask`, or `mid`:

```python
QuoteBar(symbol, start_time, end_time, bid=Ohlc(...), ask=Ohlc(...),
         mid=Ohlc(...), source="PROVIDER", source_provenance=("PROVIDER",))
```

* UTC timestamps and exactly 60 seconds;
* BID/ASK required together; a single side or missing mid is rejected;
* ask open/close may not be below bid open/close;
* one price basis per symbol feed; sorted, unique, non-overlapping bars.

MID-only feeds are labelled `approximate=True` and require an explicit
`CostSchedule.mid_spread`; otherwise the trade is rejected.

An M1 timestamp discontinuity produces a `DATA_GAP` result with a structured
`DataGap`. The last valid pre-gap candle is preserved; the first post-gap candle
is evidence only and is never used as the exit or last valid mark.

### RiskApproval
```python
RiskApproval(
    signal_id=signal.signal_id,
    decision=RiskDecision(...),       # already issued; intent_id == signal_id
    volume=Decimal("0.01"),
    equity=Decimal("10000"),          # simulator-basis equity the issuer saw
    account_currency="USD",
    source="FOUNDATION_RISK_ENGINE",
    approved_at=signal.evaluation_time,
    origin=ApprovalOrigin.OPERATIONAL_FOUNDATION,   # or RESEARCH_SYNTHETIC
)
```

`signal_id`, `approval.signal_id` and `decision.intent_id` must be identical;
an intent may be spent on one entry only. `equity` is defined as
`initial_equity + realised P&L of trades closed at or before approved_at`, and
must equal the simulation equity at both approval time and simulated entry.
`origin` is required and has no operational default. Missing, null, empty and
invalid origins are rejected (`MissingApprovalOrigin` or `ValueError`); only
`OPERATIONAL_FOUNDATION` and `RESEARCH_SYNTHETIC` are accepted. It is an
explicit classification label, not cryptographic proof of authorship.
`RiskApproval.to_dict()` / `from_dict()` preserve a valid origin and reject a
missing, null, empty or invalid serialized value.

The simulator never creates or upgrades this object. It rejects a missing,
unapproved, future-dated, older-than-15-minutes, wrong-currency, wrong-identity,
mismatched-equity, misaligned or over-budget approval. `decision.risk_percent`
must be > 0 and must not exceed the protected 0.5%.

### FoundationRiskGate (disabled)
The v1.0.0 adapter called `app.risk_engine.evaluate_risk_proposal()`, which
reserves the operational position slot and appends Foundation audit rows. It is
disabled: construction raises `OperationalRiskGateForbidden`, and the simulator
never imports the risk engine or the database.

Obtain the decision in the operational process and wrap it:

```python
from app.simulation.risk import approval_from_decision
from app.simulation.enums import ApprovalOrigin

approval = approval_from_decision(
    signal, decision, volume=Decimal("0.01"), equity=Decimal("10000"),
    account_currency="USD", source="FOUNDATION_RISK_ENGINE",
    approved_at=signal.evaluation_time,
    origin=ApprovalOrigin.OPERATIONAL_FOUNDATION,
)
```

`approval_from_decision` refuses to relabel a decision whose `intent_id` does
not name the signal. `origin` is a required keyword-only argument; omitting it
is a `TypeError`, and passing `None` raises `MissingApprovalOrigin`. See
`SIMULATION_RISK_APPROVAL_INTEGRATION.md`.

### CostSchedule
```python
CostSchedule(
    mid_spread=Decimal("0.20"), mid_spread_source="OBSERVED_TICK",
    commission_per_lot_rt=None, commission_source="UNAVAILABLE",
    swap_per_lot_per_day=None, swap_source="UNAVAILABLE",
    slippage_ticks_per_side=None, slippage_source="UNAVAILABLE",
    spread_multiplier=Decimal("1"),   # 1 base; 2 or 3 explicit stress
)
```

Missing costs remain `None`; they are never interpreted as zero. See
`SIMULATION_EXECUTION_COST_MODEL.md`.

## 3. Output

`SimulationResult` exposes:

* `signals_received`, `trades`, `resolved_trades`, `unresolved_trades`,
  `rejections`, `events`, `initial_equity`, `final_equity`, `config`,
  `cost_schedule`;
* `digest()` — stable SHA-256 over trades, rejections and events, including
  approval provenance (`approval_source`, `approval_intent_id`, `approval_origin`),
  the unresolved gap evidence, last price and unrealised P&L.

`DataGap` is exported from `app.simulation`. `GapClassification` is
`INTERNAL_DATA_GAP`, `KNOWN_MARKET_CLOSURE`, `INCOMPLETE_FUTURE_COVERAGE` or
`UNKNOWN_INTERVAL`. `TradeSimulationEngine.detect_gaps(bars, calendar=None)`
returns every internal gap as evidence without resolving any trade.

### 3.1 Data gaps and unresolved trades

A `DATA_GAP` trade has `resolved=False`, `exit_time=None`, `exit_price=None`,
zero realised P&L and unchanged realised equity. Its `gap` field carries the
last valid candle/provenance, expected next timestamp, first post-gap timestamp,
missing interval/count, duration, detection time, source and classification.
It remains in `unresolved_trades`, keeps the one-position slot and is excluded
from resolved performance metrics. A later price does not resolve it.

`OPEN` (incomplete future coverage) is the end-of-feed unresolved result; it
also carries a `DataGap` classified `INCOMPLETE_FUTURE_COVERAGE`, the final
feed bar's last price and unrealised P&L. Neither outcome creates a realised
exit.

`app.simulation.reporting` provides `summarize`, `write_json` and
`render_markdown`. Reports include gross, spread-adjusted and fully
cost-adjusted tiers; the last is available only when every cost is supplied.

## 4. Data-gap classifications

| Classification | Meaning |
|---|---|
| `INTERNAL_DATA_GAP` | Expected M1 observations are missing between available candles; no trusted closure metadata says otherwise |
| `KNOWN_MARKET_CLOSURE` | A trusted injected calendar explicitly reports the interval closed; the position still remains unresolved |
| `INCOMPLETE_FUTURE_COVERAGE` | The dataset ends before the required outcome horizon; no post-gap candle exists |
| `UNKNOWN_INTERVAL` | The calendar is absent, does not cover the interval, raises, or returns a non-boolean; closure is not assumed |

## 5. Rejection codes

`INVALID_SIGNAL`, `DUPLICATE_SIGNAL`, `UNSUPPORTED_VERSION`, `STALE_SIGNAL`,
`UNKNOWN_SYMBOL`, `METADATA_MISMATCH`, `NO_FORWARD_DATA`,
`INVALID_MARKET_DATA`, `RISK_APPROVAL_UNAVAILABLE`, `RISK_APPROVAL_MISMATCH`,
`RISK_APPROVAL_EQUITY_MISMATCH`, `RISK_REJECTED`, `STALE_RISK_APPROVAL`,
`RISK_EXCEEDS_LIMIT`,
`MIN_LOT_OVERFLOW`, `INVALID_VOLUME`, `METADATA_INCOMPLETE`,
`SPREAD_UNAVAILABLE`, `SPREAD_GUARD_FAILED`, `RR_BELOW_MINIMUM`,
`POSITION_ALREADY_OPEN`, `DAILY_TRADE_LIMIT`, `DAILY_DRAWDOWN_LOCK`,
`LOSS_STREAK_COOLDOWN`.

Every rejection is recorded with its signal id, symbol, UTC timestamp and
detail; it is never silently repaired or dropped.

## 6. Errors vs rejections

* **Construction errors** (`ValueError`) — malformed `QuoteBar`, invalid
  `RiskApproval`, weakened `SimulationConfig`, duplicate/overlapping feed,
  non-`StrategySignal` input. These are programmer/data contract failures.
* **Signal rejections** — recorded in `result.rejections`; the run continues.

Callers must supply validated inputs. The simulator will not turn malformed
market data into a plausible series.
