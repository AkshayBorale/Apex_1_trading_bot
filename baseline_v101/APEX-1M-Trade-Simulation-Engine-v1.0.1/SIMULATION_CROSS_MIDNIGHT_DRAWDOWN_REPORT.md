# SIM-03 — Cross-Midnight Daily Drawdown Report (v1.0.2)

Offline / SHADOW_SIM only. All figures below are deterministic synthetic test
fixtures, not broker data.

## 1. Defect in v1.0.0

The daily baseline was created lazily on the first eligible signal:

```python
day_start = self._day_start_equity.setdefault(day, self._equity)
```

A position opened before midnight and closed at a loss after midnight changed
`self._equity` first, so the "day start" was captured *after* the loss and the
new day's drawdown looked smaller than it was.

Reproduction (packaged v1.0.0): entry 23:57, gap through the stop at 00:00 for
−2.20% of equity. The next UTC day's first signal was **accepted**; no
`DAILY_DRAWDOWN_LOCK` was recorded.

## 2. v1.0.1 rule

```
realised ledger  = [(exit_time, net_pnl)] for every resolved trade
day_open(day)    = initial_equity + Σ net_pnl where exit_time < 00:00 UTC of day
current_equity   = initial_equity + Σ net_pnl where exit_time <= signal entry time
lock if (day_open - current_equity) / day_open >= 2.0%  or day already locked
```

* Trades opened on a previous day but closed after midnight reduce current
  equity for the new day while the baseline stays at the day boundary.
* The lock set is sticky per UTC day; it is never cleared intraday.
* A bar starting exactly at 00:00 belongs to the new day. An exit at exactly
  00:00 is `exit_time >= midnight`, so it counts in the new day's flow but not
  in its opening equity.
* No system clock is read; ordering is by immutable timestamps only.

## 3. Regression results

| Case | Fixture | Expected | Result |
|---|---|---|---|
| Loss opens before midnight, closes after | 23:57 entry, 00:00 gap, −2.20% | Day 2 locked, no second entry | PASS |
| Profit opens before midnight, closes after | 23:57 entry, 00:00 gap to +4.00% | Day 2 not locked, second entry taken | PASS |
| Loss triggers the new day's lock | same as case 1 | first 00:05 signal rejected `DAILY_DRAWDOWN_LOCK` | PASS |
| Signals before and after midnight | 23:40 win, 23:57 crossing loss, 00:05 signal | two day-1/day-2 entries, then lock | PASS |
| Lock sticky for the remainder of the day | three later signals after the lock | all three rejected `DAILY_DRAWDOWN_LOCK` | PASS |
| Exact-midnight entry/exit determinism | second signal at 00:00 | exit timestamp is day 2; lock applied | PASS |
| Repeated and reversed replay | same inputs, reversed signal order | identical digest, trades, rejections, equity | PASS |

Test file: `tests/simulation/test_simulation_daily_baseline.py` (7 tests).
Example assertion from the passing suite: `day_open=10000, equity=9780.00`
produced `DAILY_DRAWDOWN_LOCK` on the first signal of the new day.

## 4. Limitation

The day boundary is the UTC calendar day. There is no broker trading calendar
offline, and no broker-date support is claimed. Session breaks, weekend rollover
and broker server-time offsets are out of scope.
