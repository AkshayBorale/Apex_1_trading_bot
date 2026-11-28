# Security limitations

This is a synthetic offline interface. Ed25519 recovery permits demonstrate signature mechanics but do not establish production operator identity, trusted hardware, process integrity, production key custody, or real broker authorization. A process attacker who can replace trusted-key configuration or code can compromise local authorization.

No broker trust root, XM signing contract, authenticated local collector, production HMAC custody, or production monotonic-anchor provider exists in this package. The reference anchor is test-only. These constraints remain fail closed and are outside R-01 through R-06. `cryptography` is isolated to v1.0.1 requirements and was not installed or added to project-wide requirements.
