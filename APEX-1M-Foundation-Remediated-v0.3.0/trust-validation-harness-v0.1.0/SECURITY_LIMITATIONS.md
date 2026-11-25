# Security Limitations and Unresolved Decisions

**SYNTHETIC TEST DATA — NOT BROKER EVIDENCE**

- No broker-origin authenticity is established.
- No actual XM or MT5 evidence, terminal, account, broker API, or signing key was used.
- Local HMAC is not a broker signature. An administrator who can replace both a local key and its database can defeat a local-only HMAC design.
- Synthetic test success is not broker integration success, trading profitability, production security, or execution authorization.
- No order execution, adapter, collector, durable risk store, or broker calendar is implemented.
- The test harness is not a certified security product or a complete security audit.
- Category A rows are hypothetical interface-contract fixtures. Their Boolean verifier stub is not cryptographic signature verification and does not establish any vendor signing capability.
- Static isolation checks are limited to recorded hashes, Git path state, and a Python AST scan. They cannot prove absence of all possible behavior.
- Freshness thresholds and consistency windows in fixtures are synthetic. No production threshold is specified by the design.
- Trade-date rules, weekend/holiday/DST handling, day-start equity, cost attribution boundaries, ownership policy under all hedging/netting cases, accepted currency-conversion sources, recovery authority, raw evidence retention, trust-root custody, and external audit anchoring remain open.

## Owner decisions retained

These correspond to `design/trust-boundary-review-v1.0.0/OPEN_DECISIONS.md`: origin-authenticity requirement; account/server enrollment; broker day/timezone/calendar; day-start equity; local collector trust; completeness semantics; margin-mode/foreign-position rules; retention/privacy; local adversary scope; independent trust anchor; rollback recovery authority; broker signing availability; supported currency/economic model; and storage topology. Synthetic test values do not resolve these decisions.

**Successful synthetic trust validation does not establish broker-origin authenticity, broker integration readiness, trading profitability, production security or execution authorization.**
