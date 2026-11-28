# Security limitations

- Synthetic records cannot prove broker origin or completeness. The project has no broker trust root; no Class A verification is implemented.
- Class B local observation is not broker authentication. Class C HMAC proves only local integrity relative to the current local key; replacing the database and key together can validate a forged record. Class D values remain untrusted.
- The sequence store is a deterministic local JSON simulation, not production persistence. Atomic replacement and backup checks model behavior only.
- The synthetic calendar is a list of allowed transitions, not a broker calendar or proof of rollover.
- The cost model verifies unique synthetic attribution and explicit conversion direction. It does not provide live contract specifications, quotes, or broker cost feeds.
- Positive results mean only `ACCEPT_FOR_SYNTHETIC_TEST`; no order, adapter, broker, MT5, XM, network, VPS, or execution capability is included.
- The existing design does not define how broker pagination or ownership metadata is authenticated. Tests enforce fail-closed behavior when those synthetic records are incomplete or inconsistent.

Mandatory project state: G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; execution SHADOW_SIM ONLY; broker connectivity prohibited; MT5/XM integration not implemented; live and demo execution prohibited; baseline EA, application code, existing application tests, and existing static audit unchanged.
