<!-- HISTORICAL: Historical security scan report; no external SAST completion is claimed by Revision 4.3. -->

# Security Scan Report — 0.4.0

## Automated checks

- `python tools/static_audit.py`: parses all `app/*.py`; rejects broker/network/order-routing/ML imports and
  dangerous calls; verifies migration helper call sites are confined to `_run_migrations`.
- Python `compileall` over application, test and tool source.
- `rg` scan for `OrderSend`, `order_send`, `WebRequest`, MT5/network clients, prohibited ML imports and
  vacuous assertions.
- Versioned GitHub Actions workflow runs pytest, `compileall` and the static boundary scan on Python
  3.12/Linux. `requirements-ci.txt` pins pytest 8.4.2; the static scanner uses only the standard library.

## Results and limits

The application has no order-routing, network client, MT5/XM integration, or optional ML import. SQLite
migration DDL is confined to versioned migration execution; runtime APIs only verify the schema version.
Audit records link to intent IDs and new signatures chain to the previous signature; UPDATE/DELETE triggers
reject ordinary mutation, and `verify_audit_log()` detects signature/chain changes.

v0.4.0 hardening relevant to the confirmed audit findings:

- No approval can be produced without an explicit `db_path`, so a risk decision always has an audit
  destination; the audit writer resolves positional and keyword calls through the real call signature.
- Day-start drawdown denominators are bounded against observed equity, so an implausible or tampered
  denominator fails closed rather than masking a breach.
- Broker-date rollover jumps that skip a trading weekday are rejected; authorized gaps and every rollover
  archive the outgoing day, so no daily risk/lock history is silently discarded.
- Dispatched position reservations are released only with a named reconciliation reference, recorded as an
  audited `RESERVATION_RECONCILED` event; no timeout can free a dispatched claim.
- Restart reconciliation now uses the hardened connection factory with foreign keys enforced.

Ruff, mypy, Bandit, pip-audit and external SAST are not installed in this environment and were not run. The
static scan is not a substitute for those tools. SQLite triggers and a local HMAC key cannot defend against a
privileged local operator; the chain head is not externally anchored. Broker snapshot authenticity and
component accounting are unverified. No network/broker/VPS access occurred.

## Evidence-interface v1.0.1 R-1 remediation status

The independent review at `R1_REMEDIATION_INDEPENDENT_REVIEW.md` found the original direct `consume()` bypass and confirmed it at the vulnerable baseline. The public method now fails closed. The review also demonstrated that an in-process Python sentinel is importable and bypassable; that sentinel has been removed. The remaining private persistence method is explicitly documented as an in-process trust convention, not a security boundary. All external/untrusted evidence must enter through `validate_and_consume_evidence()`; in-process code and dependencies are trusted. Do not load untrusted plugins into this process.

The v1.0.1 evidence-interface pytest suite is now included in the GitHub Actions offline workflow, alongside the application suite, compile check and runtime-boundary scan. Exact-commit verification completed successfully on source commit `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7` in GitHub Actions run [46208802806](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46208802806): application suite 740/740 passed; evidence-interface v1.0.1 suite 119/119 passed; compileall and offline runtime-boundary audit passed. The tracked v1.0.1 test-result report records these exact run results. The release-candidate job was interrupted by a subsequent documentation push; no release or G1 approval is claimed.
