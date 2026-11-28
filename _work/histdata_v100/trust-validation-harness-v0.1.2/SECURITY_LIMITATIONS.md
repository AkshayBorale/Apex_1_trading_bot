# Security limitations

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

- No harness result proves XM/MT5 identity, data origin, query completeness, or economic correctness. Evidence classes A/B/C/D retain the v1.0.0 design meaning; local HMAC remains local integrity only.
- SQLite plus a separate JSON checkpoint demonstrates local transactions, uniqueness, version CAS, restart, and rollback detection under the synthetic test setup. It does not establish production process isolation, filesystem durability, multi-writer safety, or resistance to an attacker who can restore both the database and checkpoint.
- The sidecar checkpoint is not an external trust root. No hardware, remote, broker, or independently controlled anchor is implemented.
- Account/server identifiers, broker clocks, page completion markers, sequence semantics, and market data are fabricated fixtures. Freshness ages are test policies, not XM thresholds.
- Cost and PnL formulas are synthetic and use Decimal. They do not establish broker valuation, conversion, cost schedule, contract specification, or ownership semantics.
- Test-runner classification of an injected RuntimeError is verified locally. It does not prove every possible CI, pytest plugin, or deployment wrapper handles errors identically.
- Mutation checks alter disposable copies and prove selected tests fail under the selected mutations only. They are not exhaustive formal verification.
- The baseline manifest identifies protected files and hashes, but an archive containing only this harness cannot itself contain the protected application sources. Standalone package-only isolation therefore reports INCOMPLETE; full project extraction is needed for protected-file comparison.

Production freshness policy, broker origin requirement, account/server enrollment, query completeness semantics, day-start equity, recovery authority, host threat model, and trust-anchor location remain project-owner decisions in `OPEN_DECISIONS.md`.

Mandatory status: G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM ONLY; broker connectivity prohibited; MT5/XM integration not implemented; live/demo execution prohibited; baseline EA, Magic 1001, Magic 2002, application code/tests/static audit/release artifacts unchanged.
