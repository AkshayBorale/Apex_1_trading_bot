# Baseline comparison

Before v1.0.1, the complete repository inventory contained 497 files, all SHA-256 hashed in `reports/PREIMPLEMENTATION_INVENTORY.json`. The v1.0.0 file manifest had 83 files and SHA-256 `43bd0ebe199b51062591f93bd05f2eaef38aec83d7d0ebc5ab7d81c175ad3ccb`.

| Finding | v1.0.0 reproduction | Root cause | v1.0.1 remediation |
|---|---|---|---|
| R-01 | Crafted `RecoveryPermit` using imported `_PERMIT_TOKEN` transitioned persisted recovery state. | Python module token was treated as authorization. | Signed immutable permit and verifier at the SQLite transition boundary. |
| R-02 | Zero position volume accepted. | Decimal syntax check did not require positivity. | Exact bounded positive Decimal volume check and distinct failure codes. |
| R-03 | Fresh capture with 2024 broker date accepted in 2026 context. | Only future broker dates were rejected. | Exact current-day equality; explicit historical context/window. |
| R-04 | New capture with unchanged payload rejected as replay. | Content/payload hashes had unique replay constraints. | Replay keys are evidence/capture/sequence; unchanged payload is allowed only with a new valid capture. |
| R-05 | Trusted key issuer and validity fields were not verified. | Original verifier checked only key ID/status/algorithm. | Registry binds issuer/key/public key/purpose/status and independent key/permit times. |
| R-06 | v0.1.2 test wrote original `internal-exception-probe.json`. | Test was run from its historical directory. | ZIP extraction under a temporary directory; original protected hashes checked before/after. |

`tools/baseline_probes.py` runs the unmodified v1.0.0 copy in a disposable directory. Its report proves all six findings reproduce there; v1.0.0 baseline suite: 88 passed, six finding probes: 6 passed.
