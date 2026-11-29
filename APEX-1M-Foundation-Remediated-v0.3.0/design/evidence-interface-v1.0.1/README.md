# APEX-1M Stage 2 Evidence Interface v1.0.1

This isolated, offline remediation addresses R-01 through R-06 from the v1.0.0 review and blocks caller-supplied clock poisoning at the public validation/recovery APIs. It contains no broker/MT5 connection or execution interface. The host clock adapter queries Chrony over loopback only; chronyd performs NTS synchronization. G1 remains blocked and execution remains `SHADOW_SIM ONLY`.

The package validates synthetic evidence only. Successful validation means `ACCEPT_FOR_SYNTHETIC_TEST`; it never means broker authenticated or trade authorized.

## Trusted host clock bootstrap

The public `validate_evidence()`, `validate_and_consume_evidence()`, and recovery authorization paths do not accept caller-supplied wall-clock values. The trusted host bootstrap must install the Chrony/NTS authority once before those APIs are used:

```python
from evidence_interface.bootstrap import install_host_clock_from_environment

install_host_clock_from_environment()
```

Set `APEX_TRUSTED_NTS_SOURCES` to the comma-separated source hostnames copied from the reviewed host Chrony configuration. No default source list is assumed. If the allowlist or Chrony/NTS health is missing, invalid, stale, or outside policy, validation returns `CLOCK_UNTRUSTED` and fails before replay-state reads/writes. See `CHRONY_NTS_DEPLOYMENT_REQUIREMENTS.md` before configuring a host.

After a clock fault, an operator/bootstrap may call `recover_host_clock_after_verified_health()` only after independently checking host time health. This re-arms the in-process adapter and never resets replay watermarks, checkpoints, or anchors.

The adapter and bootstrap are code-level only until the actual VPS configuration and allowlist are verified. Do not assume the production host is configured because offline tests pass.

## Run

`cryptography>=41,<51` is declared only in this directory's `requirements.txt`; version 50.0.2 was already available and no dependency was installed. Run `python3 tools/run_tests.py all recovery volume broker_date replay key_registry isolation` from this directory's parent project root, followed by `tools/mutation_checks.py` and `tools/verify_v101_protected.py`.

See `BASELINE_COMPARISON.md`, `IMPLEMENTATION_REPORT.md`, `SECURITY_LIMITATIONS.md`, and the generated reports.
