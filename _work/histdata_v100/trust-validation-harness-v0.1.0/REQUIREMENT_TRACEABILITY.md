# Requirement Traceability

**SYNTHETIC TEST DATA — NOT BROKER EVIDENCE**

## Master audit findings

| Finding | Design requirement | Harness component | Test IDs | Acceptance evidence |
|---|---|---|---|---|
| MA-02 | Reservation release requires complete, account-bound, fresh, replay-safe matching evidence; a reference string alone is not evidence. | reservation_scenarios.py; completeness_validator.py | C01–C15; B37–B50 | A fabricated string cannot release; only matching complete fixture succeeds. |
| MA-03 | Broker date cannot advance by caller assertion; rollover needs bound, sequential evidence and sticky locks. | rollover_scenarios.py | D01–D15 | Synthetic sequential date accepted; caller/future/jump/replay/restart cases rejected. |
| MA-04 | Account-wide and APEX-isolated drawdown use net P&L and fixed limits. | drawdown_scenarios.py | E01–E30 | Decimal risk/drawdown scenarios exercise 0.5%, 2%, 1-position, 5-trade and cooldown rules. |
| MA-05 | Local integrity is distinct from broker-origin authenticity; absent trust root fails closed. | evidence_classifier.py; evidence_validator.py; audit_integrity_scenarios.py | A01–A13; H01–H16 | No B/C/D class satisfies A; HMAC cannot satisfy broker-origin requirement. |
| MA-08 | Writer/process isolation and durable storage require target-host controls beyond this harness. | verify_isolation.py (static repository scope only) | H06–H14; I08 | No OS/database writer isolation claim; target-host controls remain not implemented. |
| MA-09 | Recovery and restart must preserve evidence, high-water and locks. | sequence_validator.py; rollover_scenarios.py; drawdown_scenarios.py | B33; D11–D12; E28–E29 | Synthetic reset/restart cases fail closed. |
| MA-23 | Freshness is independent per symbol and evidence surface with coherent capture windows. | freshness_validator.py | B11–B24 | Injected clock and surface checks; configured thresholds are synthetic only. |
| MA-37 | Unsupported profit/account currencies or conversion paths reject. | cost_validation.py | G11–G17 | No FX conversion is invented; unsupported paths reject. |
| MA-38 | Inconsistent tick and contract economics reject rather than selecting the larger estimate. | cost_validation.py | G01–G10; G18–G24 | Synthetic dimensional identity/tolerance check rejects mismatch. |
| MA-40 | Local HMAC/key custody has explicit filesystem and administrator limits. | audit_integrity_scenarios.py | H01–H16 | Local integrity test only; no external trust anchor is claimed. |
| MA-43 | Every relevant surface must be independently fresh and identity-bound. | freshness_validator.py; account_binding_validator.py | B01–B24; B47–B50 | Missing/mismatched/stale fixture is rejected. |

## Capital-protection invariants

| Invariant | Test IDs | Harness reference behavior |
|---|---|---|
| Per-trade risk maximum 0.5% of equity | E01–E02; SUPPORT-01 | Decimal boundary accepts equality; above-limit rejects. |
| Daily drawdown maximum 2.0% | E03–E04 | 2% boundary is fail-closed; above limit rejects. |
| Check account-wide and APEX-isolated drawdown | E05–E06; E27 | Both paths are represented; production attribution remains an owner decision. |
| APEX realized and floating net P&L | E06–E08; E15 | Synthetic realized/floating inputs affect safety gate. |
| Commission and swap included exactly once | E09–E12; G20–G24 | Included in synthetic net; exact production attribution unresolved. |
| Maximum one concurrent APEX position | E13 | Second position rejects. |
| Five logical trades per broker date | E14 | Sixth trade rejects. |
| Three net losses trigger 30-minute cooldown | E15–E17 | Before expiry rejects; synthetic after-expiry fixture accepts. |
| Spread/stop-distance at most 20% | E19 | Above threshold rejects. |
| Minimum-lot overflow rejects | E18; G10 | Synthetic min-lot risk overflow rejects. |
| Future design requires SL and TP | E20–E21 | Missing either rejects. |
| No martingale, grid, or averaging down | E22–E23 | Attempts reject. |
| ML cannot increase risk or override controls | E24 | Raised risk rejects. |
| Daily locks persist across restarts/recovery | E28–E29 | Synthetic sticky lock flag rejects. |
| Broker date cannot be caller-changed | D04–D15; E07 | Caller override and unverifiable rollovers reject. |
| No stale/incomplete account state accepted | B12–B24; B38–B50; E25–E26 | Missing/stale states reject. |

## Scope note

The harness is not the production implementation and does not close any MA finding or blocker. Test rows demonstrate the isolated reference rules only; they do not prove broker data properties, durable state behavior, target-host permissions, or realized economic semantics.
