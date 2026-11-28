# APEX-1M Strategy Engine — v1.0.1 Remediation Report

Date: 2026-11-26 · Branch: `feature/market-data-engine-v1.0.0` ·
Mode: **OFFLINE / SHADOW_SIM ONLY** · No commit, no push, no merge.

Status: **READY FOR INDEPENDENT REVIEW**. This is not acceptance, profitability,
production readiness, demo readiness or live readiness. G1 remains BLOCKED and
Phase 2.3 remains NOT AUTHORIZED.

---

## 1. Baseline recorded before editing

| Item | Value |
|---|---|
| Branch | `feature/market-data-engine-v1.0.0` |
| Pre-existing working-tree entries | `.DS_Store` modified, `APEX-1M-Foundation-Remediated-v0.3.0.zip` deleted (both preserved untouched) |
| Full suite | `python3 -m pytest tests/ -q` → **510 passed**, exit 0 |
| Strategy suite | `python3 -m pytest tests/strategy -q` → **158 passed**, exit 0 |
| Protected hashes | 13 files recorded; all matched at baseline |
| Engine/config/scoring | `1.0.0` / `apex-strategy-config-1.0.0` / `quality-score-1.0.0` |

Nothing was tuned during remediation: scoring weights, grades and every
strategy threshold are unchanged.

---

## 2. Finding remediation table

| Finding | Original defect reproduced | Implementation changed | Regression test | Final result |
|---|---|---|---|---|
| STRAT-01 | Yes — same M1 start time, altered OHLC/volume/provenance/price basis passed | `app/strategy/market_adapter.py`: `anchor_mismatch`, `validate_anchor`, `_validate_snapshot_envelope`, `_validate_series_shape`; exact full-field equality for M1 and M5, HEALTHY + eligible required on the canonical path | `test_market_anchoring.py` (altered OHLC/volume/source/basis, stale M1/M5, missing M5 snapshot, wrong symbol/timeframe, incomplete/future/duplicate/overlap, valid lookback) | Pass |
| STRAT-02 | Yes — forged `StrategyContext` values were consumed directly | `app/strategy/engine.py`: `canonical_context`; every entry point rebuilds from snapshot + validated series + configured profile | `test_canonical_context.py` (forged indicators, weaker profile, regime, metadata, inconsistent series, ineligible snapshot, unknown symbol) | Pass |
| STRAT-03 | Yes — tracker filtered by end time and sorted input | `app/strategy/evaluation/outcome_tracker.py`: `validate_forward_candles` rejects wrong symbol/timeframe/status, non-UTC, pre-entry candle, duplicates, overlap, unsorted | `test_outcome_validation.py` | Pass |
| STRAT-04 | Yes — two full spreads were charged and reported as the base round trip | `app/strategy/costs.py`: `estimate_cost` half spread each leg, `spread_multiplier` and explicit stress labels; report `cost_model` | `test_costs_accounting.py` | Pass |
| STRAT-05 | Yes — comparison was reversed and only `>` was checked | `app/strategy/models.py`: `StrategySignal` exact UTC equality and HEALTHY source; `signals/signal_validator.py`: equality, UTC, quality, symbol, metadata version, identity; generator copies candidate quality | `test_signal_timestamp_identity.py` | Pass |
| STRAT-06 | Yes — any earlier close beyond a boundary validated a retest | `app/strategy/strategies/breakout_event.py`: `is_confirmed_breakout_candle`, event chain, `prior_breakout_event`; `breakout_retest.py` requires an active prior event | `test_breakout_events.py` (wick-only, weak, expired, failed boundary, new event, no prior event) | Pass |
| STRAT-07 | Yes — each continuation candle produced a new immediate breakout | `breakout_event.py` + `opportunity/deduplicator.py`: deterministic `BEV_…` identity; one immediate candidate per episode; retest independent | `test_breakout_events.py`, `test_deduplication_bounded.py` | Pass |
| STRAT-08 | Yes — consecutive candles at a boundary counted as separate touches | `app/strategy/indicators/market_structure.py`: `_boundary_visits` clustering | `test_range_interactions.py` | Pass |
| STRAT-09 | Yes — drawdown/streak depended on caller order | `app/strategy/evaluation/performance_metrics.py`: validated identities, `(resolved_at, signal_id)` ordering, unresolved separated | `test_performance_chronology.py` | Pass |
| STRAT-10 | Yes — `_emitted`/`_geometry` grew without bound | `app/strategy/opportunity/deduplicator.py`: evaluation-time retention, FIFO capacity, event retention, `statistics()` | `test_deduplication_bounded.py` | Pass |
| STRAT-11 | Yes — `SESSION_DAILY` implied a venue session that does not exist | `app/strategy/indicators/vwap.py`, `config.py`: `UTC_CALENDAR_DAY`, elapsed `ROLLING_24H`, documented `ROLLING_BARS` fallback, `VWAP_POLICY_STATUS` | `test_vwap_policy.py` | Pass |
| STRAT-12 | Yes — adapter read `engine.m1`/`engine.m5` directly | `app/strategy/history_provider.py`: `HistoryProvider` protocol, `MarketDataHistoryProvider`, typed errors; all other modules are mapping-free | `test_market_anchoring.py` (provider failures, filtering, corruption, source-isolation scan) | Pass |
| STRAT-13 | Yes — audits assumed the full foundation tree | `tools/strategy_documentation_audit.py`: standalone audit with `--root`, separate from foundation audits | `test_documentation_audit.py` | Pass |

---

## 3. Additional findings fixed in this revision

| Finding | Change | Evidence |
|---|---|---|
| `MarketSeries` accepted duplicate start times and naive evaluation timestamps | Explicit UTC and duplicate checks | `test_market_anchoring.py` |
| `context_from_series` sorted caller input, hiding unsorted data | Sorting removed; `MarketSeries` rejects unsorted/overlapping input | `test_market_anchoring.py` |
| Candidate could claim HEALTHY quality without an eligible source | `Candidate.source_snapshot_quality` / `source_snapshot_eligible`, copied from the validated snapshot; `build_signal` refuses otherwise | `test_signal_timestamp_identity.py` |
| Breakout strategy had no event identity in its trace | `BREAKOUT_EVENT_CONFIRMED` evidence and `breakout_event_id` on the candidate | `test_breakout_events.py` |
| `_no_trade_result` did not name the data gate in its notes | Notes now start with `DATA_NOT_ELIGIBLE` | `test_canonical_context.py`, existing scanner tests |
| Performance grouping could silently drop unresolved ordering guarantees | Group summaries use the same validated chronology path | `test_performance_chronology.py` |

---

## 4. Capital protection and boundaries

Unchanged: 0.5% risk per trade, 2.0% daily drawdown lock, 1 concurrent APEX
position, 5 logical trades/day, 3-loss breaker, 30-minute cooldown, spread/stop
≤ 20%, minimum 1:2 net reward/risk, no martingale, grid or averaging down.

No MT5/XM/broker connection, no `OrderSend`, no `WebRequest`, no network access
and no execution path was introduced. The existing bot and the Magic 1001
baseline EA are untouched. APEX remains Magic 2002.

Protected files (13) were hashed before and after remediation; all are
byte-identical. The hash list is embedded in
`tests/strategy/test_safety_boundaries.py`.

---

## 5. Verification commands

| Command | Exit | Result |
|---|---:|---|
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/strategy -q -ra` | 0 | **282 passed**, 0 failed, 0 skipped |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/ -q -ra` | 0 | **634 passed**, 0 failed, 0 skipped |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m compileall -q app/strategy tools` | 0 | all modules compile |
| `PYTHONDONTWRITEBYTECODE=1 python3 tools/static_audit.py` | 0 | offline boundary clean |
| `python3 tools/strategy_probe.py` | 0 | six fixtures produce the expected strategy |
| `python3 tools/strategy_synthetic_replay.py --days 25` | 0 | 38,325 scans · 43 discovered · 13 qualified · 11 outcomes |
| `python3 tools/strategy_documentation_audit.py` | 0 | standalone audit passes |
| `unzip -t APEX-1M-Strategy-Engine-v1.0.1.zip` | 0 | archive integrity |
| `shasum -a 256 -c STRATEGY_V101_PACKAGE_SHA256.txt` | 0 | every packaged file matches |

All commands above were also run from a clean extraction of the standalone
ZIP: **282** strategy tests, **634** total tests, compileall, static audit,
probe, documentation audit, full 25-day replay and the per-file hash check all
exited 0.

---

## 6. Remaining limitations

* No broker bid/ask history, commission, swap or realised slippage offline.
  Performance figures are labelled SYNTHETIC and are not evidence of edge.
* The 3–4 qualified candidates/day target is a research target, not a quota and
  not demonstrated on real history.
* OHLC-only outcomes cannot reconstruct tick order; same-candle stop/target is
  conservatively scored as a stop.
* Breakout event identity is reconstructed from the current M5 consolidation
  window; a future foundation history accessor would allow a longer event
  archive without changing the Strategy Engine interface.
* `UTC_CALENDAR_DAY` is an explicit UTC calendar reset, not a broker session.
* Synthetic qualified frequency is 0.52/day after the fixes (v1.0.0's 2.40/day
  was inflated by retests without confirmed events and clustered touches). The
  3–4/day research target is not demonstrated and no threshold was relaxed.

---

## 7. Handover artifacts

| Artifact | Location |
|---|---|
| Standalone package | `../APEX-1M-Strategy-Engine-v1.0.1.zip` (repository root) |
| Package manifest | `STRATEGY_V101_PACKAGE_SHA256.txt` (138 files) |
| Test report | `STRATEGY_TEST_REPORT.md` |
| Frequency/performance comparison | `STRATEGY_SYNTHETIC_REPLAY_COMPARISON_V101.md` |
| Protected hash comparison | `STRATEGY_PROTECTED_HASH_COMPARISON_V101.md` |
| Documentation audit output | `reports/STRATEGY_DOCUMENTATION_AUDIT_OUTPUT.txt` |
| Git/work-tree report | `reports/STRATEGY_GIT_WORKTREE_V101.txt` |
| Replay reports | `reports/strategy_synthetic_replay.json`, `reports/strategy_synthetic_replay_v100_baseline.json`, `reports/STRATEGY_EVALUATION_REPORT_v100_BASELINE.md` |
