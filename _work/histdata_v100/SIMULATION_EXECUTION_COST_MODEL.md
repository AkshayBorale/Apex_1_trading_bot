# Trade Simulation Engine v1.0.1 — Execution and Cost Model

Offline, hypothetical measurement only. Nothing here is broker execution.

## 1. Price basis and sides

| Data | Long entry | Long exit | Short entry | Short exit |
|---|---|---|---|---|
| BID + ASK | ask | bid | bid | ask |
| MID only | mid | mid | mid | mid |

With BID/ASK data the simulator uses the actual executable side for entry and
the opposite side for exits. Midpoint is never described as executable BID/ASK.
A MID-only feed is marked `approximate=True` on every trade, counted in the
report and disclosed as a limitation; it also requires an explicit observed
spread before a trade may be entered.

## 2. Entry, exits and ambiguity

* Entry occurs at the executable open of the first completed M1 bar at or after
  the signal evaluation timestamp. There is no delay and no limit-order fill
  assumption.
* Exits are checked from the **following** bar onward, avoiding an entry-bar
  lookahead.
* A gap through the stop or target at an exit bar open resolves immediately at
  that open (worse or better than the level; no favourable intrabar inference).
* If stop and target are both inside one bar, the outcome is **STOP**.
* Position expiry exits at the executable open of the first bar at/after
  `max_holding_minutes` (default 240).
* End of feed without an exit is `OPEN` with unrealised P&L/R; it is excluded
  from wins, losses, equity, drawdown and streaks.

## 3. Position sizing and risk

The simulator does not choose an approval. It consumes an approved
`RiskDecision`, then verifies:

```
unit_value = contract_size, or tick_value / tick_size
stop_distance = |executable_entry - signal.stop_loss|
risk_amount = volume * stop_distance * unit_value
budget = current_equity * 0.005
```

Reject when the minimum lot exceeds the budget (`MIN_LOT_OVERFLOW`), the
approved volume exceeds it (`RISK_EXCEEDS_LIMIT`), volume is outside
broker min/max or off the volume step (`INVALID_VOLUME`), metadata lacks
contract/tick economics (`METADATA_INCOMPLETE`), spread is missing
(`SPREAD_UNAVAILABLE`), `spread / stop_distance > 0.20`
(`SPREAD_GUARD_FAILED`) or actual reward/risk is below 1:2
(`RR_BELOW_MINIMUM`).

Maximum 0.5% risk, 2% daily drawdown lock, one concurrent position, five
entries per UTC day, three completed losses → 30-minute cooldown. No
martingale, grid or averaging down. UTC day is used because no broker calendar
exists offline; it is not a broker session.

## 4. Cost tiers

### Gross
Mid-reference P&L before any spread charge:

```
gross = side-signed(entry_mid, exit_mid) * volume * unit_value
```

For BID/ASK, the entry mid is reconstructed from the entry observation and half
the observed **entry** spread, and the exit mid from the exit observation and
half the observed **exit** spread. For MID-only it is the mid price.

### Spread-adjusted
```
round_trip_spread = entry_spread + exit_spread
spread_cost = round_trip_spread / 2 * volume * unit_value * spread_multiplier
spread_adjusted = gross - spread_cost
```

Entry and exit spreads are independent. For BID/ASK the entry spread is
`entry_bar.ask.open - entry_bar.bid.open`; the exit spread is the exit bar's
first observable spread, floored at the entry spread (the spread at an intrabar
stop/target touch is not observable from OHLC and is never fabricated). For
MID-only both sides use the explicit `CostSchedule.mid_spread`. One round-trip
spread is the base model; 2x and 3x are stress scenarios and are never labelled
base. For BID/ASK the cost function asserts
`gross - executed == spread_cost`, so the executable-side P&L is preserved
exactly.

### Fully cost-adjusted
```
fully = spread_adjusted - commission - swap - slippage
commission = commission_per_lot_rt * volume
swap = swap_per_lot_per_day * volume * holding_days
slippage = slippage_ticks_per_side * tick_size * unit_value * volume * 2
```

`fully` is produced **only** when spread, commission, swap and slippage are all
available. Otherwise it is `None`; the report says `UNAVAILABLE` and does not
present a fully cost-adjusted result.

## 5. Stress sensitivity

The report evaluates expectancy under spread multipliers 1x, 2x and 3x from the
per-trade base spread cost. 1x is the base; 2x/3x are stress only. They are
reported separately and never replace the base tier.

## 6. P&L, R and equity

```
risk_amount = volume * stop_distance * unit_value
gross_r = gross / risk_amount
spread_adjusted_r = spread_adjusted / risk_amount
fully_adjusted_r = fully / risk_amount
```

Equity changes on resolved trades using fully adjusted P&L when all costs are
available, otherwise spread-adjusted. Gross-only results are never used for
equity when a spread is available.

Synthetic results in this package use explicit synthetic price/spread fixtures.
They are not broker data and are not evidence of profitability. Commission,
swap and realised slippage are `UNAVAILABLE`; no value is invented for them.
