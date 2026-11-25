# APEX-1M Trust Validation Harness v0.1.1

An offline, synthetic-only reference harness for exercising trust-boundary decisions. It does not connect to a broker, authenticate broker-origin evidence, execute trades, or change application behavior. All positive outcomes are labeled `ACCEPT_FOR_SYNTHETIC_TEST` and must not be interpreted as operational readiness.

## Run

From the repository root:

```sh
python3 trust-validation-harness-v0.1.1/tools/run_all.py
```

Run only the unit/scenario suite:

```sh
python3 -m pytest -p no:cacheprovider trust-validation-harness-v0.1.1/tests -q
```

The runner obtains test counts from pytest JUnit XML, runs isolation once, then runs the existing application tests and the repository's static, documentation, and arithmetic audits. Reports are stored in `reports/`. The detached checksum covers `CHANGE_MANIFEST.md`.

## Scenario coverage

The scenario registry contains independent IDs B15, B33, C02, D04, E08, and H12. Tests also isolate completeness pagination, reservation reconciliation, sequence persistence/restart, rollover transitions, ownership modes, cost identities and FX direction, and drawdown derivation.

## Trust limits

The evidence fixtures are fabricated, local records. A local HMAC can detect modification relative to a local key, but replacing both key and database can produce a new valid local HMAC. There is no broker trust root in the design; origin remains untrusted. Sequence files simulate local persistence only. Synthetic calendar transitions do not establish a broker's actual business date. See `SECURITY.md` and `ARCHITECTURE.md`.
