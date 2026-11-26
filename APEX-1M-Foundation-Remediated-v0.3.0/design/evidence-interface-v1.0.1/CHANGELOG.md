# Changelog — v1.0.1

- R-01/R-05: replaced accessible permit token with Ed25519 signed, scoped, time-bounded recovery permits and explicit public-key registry.
- R-02: made position and deal volumes bounded positive Decimals (maximum 1,000,000; up to 8 fractional digits).
- R-03: required exact current broker date or a trusted historical-query authorization.
- R-04: retained identity/capture/sequence replay protections while permitting new captures with unchanged payload.
- R-06: runs v0.1.2 only from a temporary ZIP extraction and verifies original report/archive hashes.

v1.0.0 remains unchanged historical evidence.
