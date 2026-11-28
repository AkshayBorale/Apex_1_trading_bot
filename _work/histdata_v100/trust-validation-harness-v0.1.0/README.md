# APEX-1M Trust Validation Harness v0.1.0

**SYNTHETIC TEST DATA — NOT BROKER EVIDENCE**

This isolated Python harness exercises proposed trust-boundary and capital-protection rules with deterministic fictional inputs. It is an offline design-validation artifact, not part of the APEX application.

It exercises explicit evidence classes, account/server binding, injected-clock freshness, sequence and replay rejection, completeness checks, reservation reconciliation, date rollover, drawdown and exposure limits, ownership checks, symbol-cost consistency, HMAC boundaries, deterministic outcomes, and static isolation checks. The full mandatory ID catalog appears in [TEST_CATALOG.md](TEST_CATALOG.md); each run's outcomes appear in [TEST_RESULTS.md](TEST_RESULTS.md) and `reports/test-results.json`.

It does not connect to XM, MetaTrader 5, a terminal, a broker, or a network. It does not initialize a terminal, read account history, execute orders, or implement an adapter. It does not import application modules. Its synthetic rules are not a production trust layer.

## Run

From the repository root:

```bash
python3 -m pytest -p no:cacheprovider trust-validation-harness-v0.1.0/tests -q
```

```bash
python3 trust-validation-harness-v0.1.0/tools/run_all.py
```

```bash
python3 trust-validation-harness-v0.1.0/tools/verify_isolation.py
```

The runner uses the installed `pytest` only. The harness code uses the Python standard library and makes no network calls. It does not alter project dependencies or pytest configuration.

## Interpret results

`ACCEPT_FOR_SYNTHETIC_TEST` means only that the selected synthetic fixture passed the reference checks. It never grants a trading decision. Each rejection has a deterministic reason list and rejected scenarios do not become accepted through missing values or fabricated reference strings. Hypothetical A-category interface cases are marked in reports and are not evidence of an XM/MT5 signature protocol.

The harness has no broker public key, signing protocol, or authoritative broker trust root. Synthetic inputs make adversarial cases reproducible without exposing personal or account data. Local HMAC cases demonstrate local byte integrity only. A successful synthetic test does not prove broker authenticity or production readiness.

The freshness limits used in tests are named synthetic values. They are not adopted production thresholds. Owner decisions and unresolved design questions are listed in [SECURITY_LIMITATIONS.md](SECURITY_LIMITATIONS.md).
