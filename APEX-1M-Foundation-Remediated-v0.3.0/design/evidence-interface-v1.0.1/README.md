# APEX-1M Stage 2 Evidence Interface v1.0.1

This isolated, offline remediation fixes R-01 through R-06 from the v1.0.0 review. It contains no broker/MT5 connection, no network client, and no execution interface. G1 remains blocked and execution remains `SHADOW_SIM ONLY`.

The package validates synthetic evidence only. Successful validation means `ACCEPT_FOR_SYNTHETIC_TEST`; it never means broker authenticated or trade authorized.

## Run

`cryptography>=41,<51` is declared only in this directory's `requirements.txt`; version 50.0.2 was already available and no dependency was installed. Run `python3 tools/run_tests.py all recovery volume broker_date replay key_registry isolation` from this directory's parent project root, followed by `tools/mutation_checks.py` and `tools/verify_v101_protected.py`.

See `BASELINE_COMPARISON.md`, `IMPLEMENTATION_REPORT.md`, `SECURITY_LIMITATIONS.md`, and the generated reports.
