# Security and trust limits

This package is an offline test harness. It consumes only synthetic evidence and makes no claim that records came from a broker.

- Class B means local observation in the design vocabulary; it is not cryptographic broker authentication.
- Class C means a local HMAC integrity check. It does not establish origin, and a replacement database plus replacement key can validate together.
- Class D caller values remain untrusted and are never authoritative for completeness, sequence acceptance, cost identity, or derived PnL.
- There is no Class A evidence implementation or project broker trust root. Origin checks fail closed as `REJECT_UNTRUSTED`.
- The sequence store and rollover calendar are synthetic models. They are not production persistence, broker feeds, or a trading policy.

Do not use this harness to authorize orders, unlock production risk, or infer broker authenticity. Project gate state remains G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, SHADOW_SIM ONLY.
