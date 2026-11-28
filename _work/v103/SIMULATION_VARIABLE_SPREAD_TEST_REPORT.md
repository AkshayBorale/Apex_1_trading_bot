# SIM-04 — Variable Spread Test Report (v1.0.2)

Offline / SHADOW_SIM only. Synthetic BID/ASK fixtures; volume 0.01 lot,
contract value 100, equity 20000. All numbers are exact `Decimal` results.

## 1. Defect in v1.0.0

Exit mids were reconstructed with the **entry** spread:

```python
half = spread / Decimal(2)      # entry spread reused for the exit
exit_mid = exit_price + half
```

Reproduction against the packaged v1.0.0: entry spread 2, exit spread 10,
volume 0.02 → charged `spread_cost = 4.00` instead of the correct `12.00`.

## 2. v1.0.1 model

```
entry_mid = entry_executable ∓ entry_spread / 2      (long pays ask, short sells bid)
exit_mid  = exit_executable  ± exit_spread  / 2
round_trip_spread = entry_spread + exit_spread
spread_cost = round_trip_spread / 2 * volume * unit_value * spread_multiplier
spread_adjusted = gross - spread_cost  ==  executable-side P&L   (asserted)
```

For BID/ASK the cost function reconciles `gross - executed` against the observed
round-trip spread and raises if they differ, so the identity cannot silently
drift.

**Intrabar exit policy.** The spread at a stop/target touch inside an M1 bar is
not observable. The deterministic conservative policy is the exit bar's first
observable spread, floored at the entry spread:

```
exit_spread = max(exit_bar.ask.open - exit_bar.bid.open, entry_spread)
```

No tick-level data is invented; MID-only feeds still require an explicit
`CostSchedule.mid_spread` and stay `approximate`.

## 3. Results

| Case | Entry spread | Exit spread | Exit used | spread_cost | Executed P&L |
|---|---:|---:|---:|---:|---:|
| Long target | 2 | 10 | 10 | 6 | 139 |
| Long target (floored) | 10 | 2 | 10 | 10 | 135 |
| Long target (equal) | 6 | 6 | 6 | 6 | 137 |
| Short target | 2 | 10 | 10 | 6 | 129 |
| Long stop | 2 | 10 | 10 | 6 | −61 |
| Long target | 4 | 8 | 8 | 6 | 139 |

Stress (entry 2 / exit 10, base cost 6):

| Multiplier | spread_cost | spread_adjusted | gross |
|---|---:|---:|---:|
| 1x (base) | 6 | 139 | 145 |
| 2x (stress) | 12 | 133 | 145 |
| 3x (stress) | 18 | 127 | 145 |

MID-only with an explicit 0.20 observed spread, 0.02 lot: `spread_cost = 0.40`,
`approximate = True`, `entry_spread == exit_spread == 0.20`.

Every case asserts `gross_pnl - spread_adjusted_pnl == spread_cost` and, for
BID/ASK, that `spread_adjusted_pnl` equals the executable-side P&L.

Test file: `tests/simulation/test_simulation_variable_spread.py` (10 tests
including the three parameterised stress cases).

## 4. Limitation

The exit-spread observation is an approximation for intrabar exits: OHLC cannot
show the spread at the touch, and a bar whose spread widened only after the
touch is not represented. The policy is conservative relative to the entry
observation, not a measurement.
