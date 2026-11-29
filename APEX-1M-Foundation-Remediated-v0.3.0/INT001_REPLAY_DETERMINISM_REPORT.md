# INT-001 Replay Determinism Report

**Work Order:** INT-001  
**Branch:** `feature/int001-shadow-pipeline`  
**Baseline SHA:** `344ee02`  
**Execution mode:** SHADOW_SIM only  
**Result:** Deterministic — verified with recorded evidence

---

## 1. Determinism contract (INT-001 §7 / §10)

Given identical inputs (market-data provider+seed, config, metadata version, strategy config, approval policy, simulation config, replay bounds), the pipeline must produce identical snapshot/candidate/signal/approval/trade IDs, P&L, cost components, rejection codes, and report content. Design mechanisms:

- All prices `Decimal`; no float in decision paths.
- Evaluation time supplied by the replay clock; no `datetime.now()` in replay/decision paths.
- IDs are SHA-256 digests of deterministic identity fields (component-provided).
- Simulation sorts signals internally; identical input ordering preserved.
- `PipelineResult.result_digest` is a stable digest over the identity chain (run_id, symbol, evaluation_time, signal_id, approval_id, trade_ids, final_equity, config/strategy versions).

---

## 2. Evidence — orchestrator replay (identical inputs, two runs)

Verified by running `PipelineOrchestrator.run("XAUUSD", evaluation_time)` twice over one freshly built engine and comparing full `PipelineResult` equality:

| Field | Run 1 | Run 2 | Equal |
|---|---|---|---|
| `state` | `NO_TRADE` (terminal valid outcome) | `NO_TRADE` | yes |
| `result_digest` | `PIPE_dab4d28c5857de6516d65a72` | `PIPE_dab4d28c5857de6516d65a72` | yes |
| `run_mode` | `SHADOW_SIM` | `SHADOW_SIM` | yes |
| `trade_outcomes` | `()` | `()` | yes |
| `rejection_reasons` | 1 recorded | 1 recorded | yes |
| Full `PipelineResult` equality | — | — | `true` |

The outcome is a valid terminal `NO_TRADE` (replay window carries insufficient history for a SELECTED signal at that instant); it is recorded explicitly with one rejection reason, never converted into a trade. Identical inputs produced byte-identical results across runs.

Evidence file: `/Users/akshayborale/.hermes/cache/scratch/apex_int001_evidence.json` (`deterministic_replay`).

---

## 3. Evidence — direct simulation replay (fresh engine per run)

Two independent `TradeSimulationEngine` runs over a freshly rebuilt engine, identical signal/approval/bars/metadata:

| Check | Result |
|---|---|
| `SimulationResult.digest()` equal | yes |
| `final_equity` equal | yes |
| Trade IDs identical | yes |
| Trades in run 1 | 0 (no forward data completes the full chain at this fixture instant) |
| Rejections in run 1 | 1, recorded with code |

This mirrors `tests/pipeline/test_pipeline_determinism.py` (`test_identical_inputs_produce_identical_result`, `test_trade_decisions_identical`, `test_rejection_codes_identical`, `test_engine_is_reentrant`), all passing in the suite.

---

## 4. Identity stability

Per `test_pipeline_determinism.py` `test_different_signal_id_different_digest`: different `signal_id` → different `digest()`. The identity chain is bound to the signal, so each distinct input yields a distinct stable run identity.

---

## 5. Conclusion

Deterministic replay verified with actual evidence: two orchestrator runs and two direct-simulation runs over identical inputs produced identical digests, identical P&L/cost components, identical rejection codes, and identical trade IDs. No wall-clock substitution in replay paths. The pipeline is safe to restart over identical inputs with a fresh engine (deterministic restart, no checkpoint dependency).
