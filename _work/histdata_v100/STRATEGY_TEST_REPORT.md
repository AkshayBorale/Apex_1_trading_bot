# APEX-1M Strategy Engine — Test Report (v1.0.1)

Date: 2026-11-26 · Python 3.9.6 · pytest · offline

---

## 1. Commands and results

Run from the package root (`APEX-1M-Foundation-Remediated-v0.3.0/`) and from a
clean extraction of `APEX-1M-Strategy-Engine-v1.0.1.zip`.

| Command | Exit | Result |
|---|---:|---|
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/strategy -q -ra` | 0 | **282 passed**, 0 failed, 0 skipped |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/ -q -ra` | 0 | **634 passed**, 0 failed, 0 skipped |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m compileall -q app/strategy tools` | 0 | all modules compile |
| `PYTHONDONTWRITEBYTECODE=1 python3 tools/static_audit.py` | 0 | `STATIC AUDIT: PASS (73 app modules)` |
| `python3 tools/strategy_probe.py` | 0 | six fixtures produce the expected strategy |
| `python3 tools/strategy_synthetic_replay.py --days 25` | 0 | 38,325 scans; report regenerated |
| `python3 tools/strategy_documentation_audit.py` | 0 | `STRATEGY DOCUMENTATION AUDIT: PASS` |
| `unzip -t APEX-1M-Strategy-Engine-v1.0.1.zip` | 0 | archive integrity |
| `shasum -a 256 -c STRATEGY_V101_PACKAGE_SHA256.txt` | 0 | every packaged file matches |

Baseline before this milestone: **510 passed** (352 foundation + 158 strategy
v1.0.0). The v1.0.1 suite adds **124** tests (116 remediation + 8 audit tests);
nothing was removed, skipped or weakened. The strategy suite is now 282 tests.

Note: `pytest` must be run as `python3 -m pytest tests/` from the package root.
A bare `pytest` also collects historical snapshot directories that are not part
of this milestone (pre-existing, unchanged).

---

## 2. v1.0.1 regression test files

| File | Count | Finding | Proves |
|---|---:|---|---|
| `test_market_anchoring.py` | 23 | STRAT-01, STRAT-12 | Exact M1/M5 anchor identity (OHLC, volume, source, price basis, provenance), stale history, missing M5, wrong symbol/timeframe, incomplete/future/duplicate/overlap, isolated provider failures and source isolation |
| `test_canonical_context.py` | 9 | STRAT-02 | Forged indicators/profile/regime/metadata/series are ignored or rejected; configured profile is authoritative |
| `test_signal_timestamp_identity.py` | 12 | STRAT-05 | Exact UTC snapshot-time equality, non-UTC offsets, HEALTHY source, metadata version, identity, geometry |
| `test_costs_accounting.py` | 9 | STRAT-04 | Half-spread legs, one full spread round trip, 2x/3x stress labels, net gate arithmetic, unavailable costs |
| `test_outcome_validation.py` | 16 | STRAT-03 | Symbol/timeframe/status/UTC/order/duplicate/pre-entry rejection, first-candle boundary, target/stop/both/neither, horizon |
| `test_performance_chronology.py` | 10 | STRAT-09 | Order-independent drawdown/streak/expectancy, tie-breaks, unresolved separation, duplicate and timestamp rejection, cost sensitivity |
| `test_deduplication_bounded.py` | 10 | STRAT-07, STRAT-10 | Event identity suppresses continuation candles, retest independence, capacity eviction, time retention, event lifecycle, long-run bound |
| `test_breakout_events.py` | 11 | STRAT-06, STRAT-07 | Confirmed event creation, wick-only/weak rejection, invalidation, new event, expiry, prior-event requirement, failed retest |
| `test_range_interactions.py` | 7 | STRAT-08 | Consecutive candles = one visit, separate visits, insufficient interactions, unchanged width bands, determinism |
| `test_vwap_policy.py` | 9 | STRAT-11 | UTC midnight reset, elapsed 24-hour window, durations, missing candles, zero/missing volume, tick-proxy label |
| `test_documentation_audit.py` | 8 | STRAT-13 | Standalone audit passes, missing/empty/section failures, structure failure, optional foundation files, CLI exit codes |

Existing v1.0.0 files (158 tests) remain in place and pass unchanged apart from
the cost-model test whose threshold was made explicit
(`test_net_gate_rejects_a_gross_compliant_setup` now tests the corrected net
arithmetic directly).

---

## 3. Determinism evidence

* All identifiers are SHA-256 digests of deterministic fields: `CAND_…`,
  `SIG_…`, `BEV_…`.
* No system clock is read in `app/strategy` (enforced by
  `test_safety_boundaries.py`).
* Reprocessing the same candle is idempotent; dedupe memory is bounded by
  evaluation time and capacity, not wall time.
* `tools/strategy_synthetic_replay.py --days 25` was run twice after the final
  code state. After normalising `generated_at`, the two JSON payloads differ
  only in `latency_ms` (wall-clock measurement); candidate frequency,
  performance, rejection breakdown and every decision identity are identical.

---

## 4. What the tests do **not** prove

* They do not establish profitability. Unit tests and synthetic fixtures show
  decision correctness, not edge.
* They do not validate against real broker history (unavailable offline).
* They do not cover commission, swap or slippage behaviour (data does not
  exist; those costs are reported `UNAVAILABLE`).
* No browser, GUI, MT5 or live-path test exists, by design.
* The synthetic 0.52 qualified/day does not demonstrate the 3–4/day research
  target.

---

## 5. Protected-file verification

`test_safety_boundaries.py::test_protected_files_are_byte_identical` compares
the SHA-256 of 13 protected files against the hashes recorded at the start of
the milestone. All 13 pass, so the capital-protection constants, risk engine,
models, database layer, symbol validator and the whole `app/market_data/`
package are unchanged. The strategy package contains no broker, execution,
network or subprocess code and reads no system clock.
