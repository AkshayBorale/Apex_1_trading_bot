# Trade Simulation Engine v1.0.2 — Test Report

Date: 2026-11-28 · Python 3.9.6 · pytest · offline

## 1. Commands and results

Run from the package root and from a clean ZIP extraction.

| Command | Exit | Result |
|---|---:|---|
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/simulation -q -ra` | 0 | **99 passed**, 0 failed, 0 skipped |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/ -q -ra` | 0 | **733 passed**, 0 failed, 0 skipped |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m compileall -q app/simulation tools` | 0 | compiles |
| `python3 tools/trade_simulation_audit.py` | 0 | PASS (7 simulation modules) |
| `python3 tools/static_audit.py` | 0 | PASS (80 app modules; offline boundary clean) |
| `python3 tools/strategy_documentation_audit.py` | 0 | PASS |
| `python3 tools/trade_simulation_report.py` | 0 | deterministic synthetic report regenerated |
| `unzip -t APEX-1M-Trade-Simulation-Engine-v1.0.2.zip` | 0 | archive integrity |
| `shasum -a 256 -c SIMULATION_PACKAGE_SHA256.txt` | 0 | every packaged file matches |

Baseline before this milestone: **634 passed** (510 Foundation/Strategy core +
124 v1.0.1 remediation tests). The simulation suite adds **63** tests (54 v1.0.1 + 9 SIM-06/SIM-07 regression tests); nothing
was removed, skipped or weakened.

## 2. Simulation test files

| File | Count | Covers |
|---|---:|---|
| `test_simulation_pricing.py` | 7 | Long ask/bid, short bid/ask, MID-only approximation, invalid/partial quotes, naive timestamps, one entry/exit event |
| `test_simulation_lifecycle.py` | 9 | Long/short target and stop, same-candle conservative stop, gap loss, expiry, unresolved, no forward data, stale signal, duplicate signal, bad feed |
| `test_simulation_risk.py` | 13 | Missing/rejected/stale/future/mismatched approvals, 0.5% risk cap, min-lot overflow, volume grid/bounds, spread guard, RR, metadata/version, protected config |
| `test_simulation_portfolio.py` | 4 | One position, five entries/day, 2% daily lock, 3-loss cooldown |
| `test_simulation_costs.py` | 5 | Full round-trip spread, commission/swap/slippage availability, fully adjusted tier, 2x/3x stress, MID explicit spread |
| `test_simulation_determinism.py` | 4 | Repeat/reversed-order replay, restart, stable unique IDs, duplicate signal |
| `test_simulation_reporting.py` | 4 | Required report sections, per-trade R multiples, deterministic JSON, synthetic/limitation disclosures |
| `test_simulation_offline.py` | 5 | Offline audit pass, forbidden import/clock/token detection, CLI exit codes, protected hashes, protected limits |
| `test_simulation_integration.py` | 3 | Strategy Engine signal/provenance intake, real Foundation risk approval, fail-closed gate without context |
| `test_sim06_sim07_regressions.py` | 9 | SIM-06 missing M1 interval DATA_GAP detection, SIM-07 explicit approval origin requirement |
| **Total** | **63** | |

## 3. Adversarial matrix

* Forged/altered market data: partial quote, swapped bid/ask, invalid OHLC,
  naive timestamp, duplicate bar, overlapping bar, mixed price basis, empty
  feed, missing forward bar.
* Signal abuse: malformed status/version/grade, duplicate identity, stale
  evaluation, unknown symbol, metadata mismatch, RR below 1:2.
* Risk abuse: no decision, rejected decision, wrong identity, stale approval,
  future approval, wrong currency, risk percent > 0.5%, volume above budget,
  minimum-lot overflow, off-grid volume, missing spread, spread/stop > 20%.
* Ambiguity: stop and target in one bar → stop; gap through stop → open,
  worse-than-1R loss; unresolved end-of-data excluded from wins/losses/equity.
* Portfolio: overlapping signal, sixth daily entry, two one-percent gap losses
  trigger the 2% lock, three losses trigger 30-minute cooldown.
* Determinism: same inputs in forward and reverse signal order, new engine,
  repeated runs — identical trades, events, rejections and digest.
* Safety: audit detects forbidden imports, system-clock reads and broker
  tokens; 13 protected hashes remain byte-identical.

## 4. Determinism evidence

`tools/trade_simulation_report.py` runs the same synthetic scenario twice and
writes `reports/SIMULATION_DETERMINISM_REPORT.txt`. Current digest:

```
85f96611d97136642cc9593055978b9ec297f92732c7e34dcc29e4f5bdcbbd43
trades=5 events=17 rejections=1
identical_trades_events_rejections=True
```

No clock is read by `app/simulation`; the audit enforces
`datetime.now|utcnow|time.time` absence. Event and trade IDs are deterministic
hashes of identity fields.

## 5. Synthetic report

`reports/SIMULATION_SYNTHETIC_REPORT.md` (machine copy:
`reports/simulation_synthetic_report.json`):

* 6 signals received, 1 rejected (`DUPLICATE_SIGNAL`), 5 entries, 4 resolved,
  1 unresolved.
* 2 wins / 2 losses; gross expectancy 0.53625R; spread-adjusted expectancy
  0.50000R; profit factor 2.0; max drawdown 2R; max consecutive losses 2.
* Fully cost-adjusted tier **UNAVAILABLE** (commission, swap, slippage absent).
* Spread sensitivity expectancy: 0.50000R (1x), 0.46375R (2x), 0.42750R (3x).

This is synthetic/hypothetical data. It is **not** evidence of profitability,
real-market frequency or production readiness.

## 6. What was not tested

* No broker/MT5/Demo/live execution exists to test.
* No real bid/ask history, commission, swap or realised-slippage feed is
  available; those costs remain `UNAVAILABLE`.
* No persistent store was introduced, by design; restart is modeled as a fresh
  engine over identical inputs.
* No screenshot/GUI test; the module is headless.
