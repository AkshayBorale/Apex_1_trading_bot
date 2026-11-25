# APEX-1M Foundation 0.4.0 — Consolidated Audit Remediation Candidate

## Documentation Revision 4.3 — 2026-11-25

Documentation/design audit package for the unchanged v0.4.0 offline application candidate. The ETH cost fixture was corrected from the incorrect `$1.05332/$1.06` result to `$2.02532`, rounded upward to `$2.03`, with reproducible Decimal arithmetic for all three illustrative assets. Trust, date, drawdown, writer and backup gaps are explicitly recorded; the new three-database and evidence-bound designs are not implemented or verified. G1 remains BLOCKED; Phase 2.3 is NOT AUTHORIZED. No broker/terminal access or application/test edits occurred.

This release closes all nine confirmed findings of the independent adversarial audit of v0.3.0 in one cycle:
overnight (cross-broker-date) close booking; evidence-gated release of dispatched position reservations;
correct SELL realized-estimate sign; bounded day-start drawdown denominators; rollover gaps that can no
longer skip a trading weekday; loss-streak integrity in the presence of unresolved partial closes; an
auditable `db_path` for every approval; broker tick-grid alignment for entry/SL/TP; and foreign-key
enforcement on the restart-reconciliation connection.

Schema version is 8. The migration adds a lossless `daily_risk_state_history` archive and logical-trade
entry/provenance timestamps, and is transactional and rollback-safe.

No capital-protection limit was weakened: 0.5% per trade, both 2.0% daily locks, one concurrent APEX
position, five executed logical trades per broker day, the three-loss/30-minute cooldown, the 0.20 spread
guard and mandatory SL/TP are unchanged. `SHADOW_SIM` is still the only permitted mode, `REAL` is still
structurally rejected, and APEX Magic remains 2002.

This is still an offline foundation candidate, not a broker-ready or trading release. No XM/MT5 integration,
order routing, demo/live use, VPS, Wine, terminal or `gold-agent` access occurred, and Phase 2.3 was not
started.

Outstanding blockers: authenticated/atomic broker snapshots and actual metadata verification; broker-sample
exact-once commission/swap/fees/slippage reconciliation; trusted broker recovery of submitted/open
reservations (the release path now exists but requires authenticated broker evidence); Linux RSS for this
exact candidate and a target-like host; an externally anchored audit-chain head; and external
lint/type/SAST tools not installed in the current environment.

Canonical test command: `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v`.
See `REMEDIATION_REPORT_V040.md` for the finding matrix, behaviour changes, regression references,
verification outputs and limitations; `TEST_OUTPUT.txt` holds the full verbose run and `SHA256SUMS.txt`
the per-file digests. Retain v0.3.0 separately; rollback means returning to the previous offline archive in
an isolated checkout. Do not deploy this candidate to MT5/VPS or any account.

## Documentation Revision 4.2 — 2026-11-25

This is a documentation/design update for the v0.4.0 offline candidate. It does not change executable code, authorize Phase 2.3, or indicate broker verification. See `REVISION_4_2_FINAL_HANDOVER_REPORT.md` for evidence and unresolved criteria.
