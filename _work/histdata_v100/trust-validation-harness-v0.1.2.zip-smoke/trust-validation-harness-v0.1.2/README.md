# APEX-1M Trust Validation Harness v0.1.2

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

This offline-only package closes four harness findings: reservation replay (TVH-121), account/server/stream binding (TVH-122), malformed-input handling (TVH-123), and independent drawdown freshness (TVH-124). It retains the v0.1.1 scenario suite and does not import application modules.

## Run

From the APEX repository root:

```sh
python3 trust-validation-harness-v0.1.2/tools/run_all.py
```

For just the current-version suite:

```sh
python3 -m pytest -p no:cacheprovider trust-validation-harness-v0.1.2/tests -q
```

The runner collects pytest JUnit XML counts dynamically, runs v0.1.1 regression and existing project gates, runs mutation checks in disposable copies, verifies hashes, and invokes isolation verification once. Reports are under `reports/`.

The final ZIP contains this directory only. To compare protected hashes after extraction, run the verifier from a full project extraction that contains the baseline files. A package-only extraction reports baseline verification as INCOMPLETE rather than claiming protected files were checked.

## Trust scope

Positive outcomes mean `ACCEPT_FOR_SYNTHETIC_TEST` only. The SQLite ledger and sidecar checkpoint are local synthetic models, not evidence of production database safety. No XM/MT5, broker, network, VPS, order, or execution capability is present. Project gate state remains G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM ONLY.
