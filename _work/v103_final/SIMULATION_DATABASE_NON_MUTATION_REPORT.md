# SIM-02 — Foundation Database Non-Mutation Report (v1.0.2)

Offline / SHADOW_SIM only. This report proves that a normal simulation run does
not create, update, delete or reserve operational Foundation records.

## 1. Defect in v1.0.0

`FoundationRiskGate.decide()` delegated to
`app.risk_engine.evaluate_risk_proposal()`. With complete broker context that
path:

1. reads/writes `daily_risk_state` through `ApexDB`;
2. calls `reserve_apex_position()` — inserts an operational
   `position_reservations` row in state `reserved`;
3. calls `log_audit_event()` — appends a signed `broker_audit_log` row.

Reproduction against the packaged v1.0.0 (`reports/SIMULATION_V100_FINDINGS_REPRODUCTION.txt`):

```
decision approved= True reason= All fail-closed risk gates passed; approval only (no execution)
broker_audit_log rows after gate.decide= 1
position_reservations rows after gate.decide= 1
```

A hypothetical simulation therefore left operational state behind.

## 2. v1.0.1 design

* `app/simulation` contains no import of `app.risk_engine` or `app.db`.
* `FoundationRiskGate` raises `OperationalRiskGateForbidden` on construction and
  on `decide()`; it contains no call to the risk engine.
* Approvals are supplied externally. `ApprovalOrigin` distinguishes
  `OPERATIONAL_FOUNDATION` (issued elsewhere) from `RESEARCH_SYNTHETIC`
  (research policy). The simulator never fabricates a Foundation approval.
* No optional evaluation adapter with a database exists; there is nothing to
  clean up because nothing is ever written.

## 3. Test method

`tests/simulation/test_simulation_foundation_isolation.py`:

1. Creates a temporary Foundation database with the real `init_db`, seeds
   `daily_risk_state` and one pre-existing signed audit row.
2. `monkeypatch`es `app.risk_engine.evaluate_risk_proposal` to raise
   `AssertionError` if the simulator calls it.
3. Records: SHA-256 of the database file, row counts for `broker_audit_log`,
   `position_reservations`, `order_intents`, `daily_risk_state`, and the daily
   state values.
4. Runs a full simulation with an `OPERATIONAL_FOUNDATION` approval (and a
   second run with rejected/duplicate signals).
5. Re-reads the same snapshot and requires exact equality.

A static test additionally asserts no file under `app/simulation` mentions
`risk_engine`, `app.db` or `from ..db`.

## 4. Results

| Check | Result |
|---|---|
| Risk engine called during simulation | Never (patched call would fail the test) |
| Database file SHA-256 before vs after | Identical |
| `broker_audit_log` rows | Unchanged |
| `position_reservations` rows | Unchanged (0 created) |
| `order_intents` rows | Unchanged |
| `daily_risk_state` values | Unchanged |
| Rejected/duplicate run mutation | None |
| Foundation DB opened for writing | Never |

## 5. Supported integration

See `SIMULATION_RISK_APPROVAL_INTEGRATION.md`. In short: obtain the decision in
the operational process, wrap it with `approval_from_decision()` (which refuses
to relabel the intent), pass it to `run()`, and keep the Foundation database out
of the simulation process path. Operational Foundation database state was
**untouched**.
