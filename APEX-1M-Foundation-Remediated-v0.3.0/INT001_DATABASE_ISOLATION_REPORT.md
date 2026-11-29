# INT-001 Database Isolation Report

**Work Order:** INT-001  
**Branch:** `feature/int001-shadow-pipeline`  
**Baseline SHA:** `344ee02`  
**Execution mode:** SHADOW_SIM only  
**Result:** Isolated — verified with recorded evidence

---

## 1. Isolation contract (INT-001 §7 / §13)

- The pipeline/simulation never imports or calls `app.risk_engine` or `app.db`.
- Foundation (`app/db.py`, schema v8: `daily_risk_state`, `order_intents`, `trades`, `position_reservations`, `broker_audit_log`, …) is protected; Simulation must not write there.
- No new database tables; no Foundation schema change; restart = fresh engine over identical inputs.
- `FoundationRiskGate` is disabled (`OperationalRiskGateForbidden` on construction).

---

## 2. Evidence — static boundary (AST scan of actual source)

| Package | Files scanned | `app.risk_engine` / `app.db` imports | Broker/execution calls |
|---|---|---|---|
| `app/pipeline` | 6 | 0 | 0 |
| `app/simulation` | all modules | 0 | 0 |

`tools/static_audit.py`: `STATIC AUDIT: PASS (86 app modules parsed; offline boundary and migration call graph clean)`.  
`tests/pipeline/test_pipeline_foundation_isolation.py`: passes — no forbidden imports, no MT5/Metatrader, no `OrderSend`/`WebRequest`.

---

## 3. Evidence — runtime Foundation DB check

Foundation DB path: `/Users/akshayborale/apex-1m/state/apex-1m.db` (returned by `app.db._get_db_path()`).

| Check | Value |
|---|---|
| DB existed before pipeline run | no (`None`) |
| SHA-256 before | `null` |
| Pipeline + simulation executed | yes (orchestrator run ×2, direct simulation run) |
| DB existed after pipeline run | no (`None`) |
| SHA-256 after | `null` |
| DB unchanged | yes (never created, never touched) |

The pipeline never creates or modifies the Foundation database — it cannot, since it never imports `app.db` or `app.risk_engine`. No operational row (`order_intents`, `daily_risk_state`, `position_reservations`, `broker_audit_log`, …) was written, reserved, or mutated.

Evidence file: `/Users/akshayborale/.hermes/cache/scratch/apex_int001_evidence.json` (`foundation_db_isolation`).

---

## 4. Evidence — approval origin

Every synthetic approval issued by the orchestrator carries `ApprovalOrigin.RESEARCH_SYNTHETIC` with source `SYNTHETIC_RESEARCH_POLICY`. `ApprovalOrigin.OPERATIONAL_FOUNDATION` is never issued by the orchestrator (asserted in `tests/pipeline/test_pipeline_adversarial.py` `test_no_operational_origin_ever_issued` and `test_pipeline_foundation_isolation.py`).

---

## 5. Conclusion

Foundation database isolation verified with actual evidence: static scan confirms zero `app.risk_engine`/`app.db` imports across `app/pipeline` and `app/simulation`; the offline static audit passes; the runtime Foundation DB file was never created or modified by any pipeline or simulation run; only `RESEARCH_SYNTHETIC` approvals are issued. The operational Foundation gate and database remain untouched.
