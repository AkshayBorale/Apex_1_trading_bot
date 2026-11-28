# Defect register

| ID | Severity | Status | Evidence |
|---|---|---|---|
| R-01 | Critical | Fixed in remediation scope | Signed permit, transition-state tests, three mutations detected. |
| R-02 | High | Fixed in remediation scope | Volume tests and positivity mutation detected. |
| R-03 | High | Fixed in remediation scope | Current/historical broker-date tests and two mutations detected. |
| R-04 | Medium | Fixed in remediation scope | Persisted unchanged-snapshot tests and three mutations detected. |
| R-05 | Medium | Fixed in remediation scope | Key registry/time/revocation tests and three mutations detected. |
| R-06 | Medium | Fixed in remediation scope | Isolated v0.1.2 execution and direct-write mutation detected. |
| L-01 | Medium | Open limitation | No production recovery identity/key custody or external monotonic anchor provider. |
| L-02 | Medium | Open limitation | No real broker signing root, authenticated collector, or broker volume-step contract. |

No unresolved Critical or High defect is known within R-01 through R-06. This does not assert zero defects or production readiness.
