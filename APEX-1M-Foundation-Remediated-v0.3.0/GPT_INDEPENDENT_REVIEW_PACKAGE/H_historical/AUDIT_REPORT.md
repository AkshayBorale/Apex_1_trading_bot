<!-- HISTORICAL: Historical audit artifact; not the Revision 4.2 audit or current acceptance evidence. -->

# APEX-1M Independent Engineering Audit Status — 0.4.0

Status: **OFFLINE REMEDIATION CANDIDATE; independent review required. Phase 2.3 remains BLOCKED.**

The independent adversarial audit of v0.3.0 confirmed nine defects: two P1 (cross-broker-date closing deals
unbookable; permanent deadlock of a `submitted` position reservation) and seven P2 (SELL realized-estimate
sign inversion; inflated day-start denominator masking a drawdown breach; forward broker-date jump clearing
the lock/counters; incomplete closing deals disarming the loss-streak breaker; positional `db_path` approval
without an audit row; off-tick entry/SL/TP approval; restart-reconciliation connection without the foreign-key
pragma).

All nine are corrected in this single remediation cycle, each with dedicated regression tests. No existing
test was deleted, skipped or relaxed; one test that asserted the defective cross-date rejection was
corrected, and two schema-version literals advanced from 7 to 8.

The verification report is [REMEDIATION_REPORT_V040.md](REMEDIATION_REPORT_V040.md). It contains the finding
matrix with file locations, the behaviour changes reviewers should examine, the schema v8 record, test and
static-check outputs, re-run audit probes, measured macOS RSS, unmeasured Linux RSS, source limitations and
the release digest. Passing offline tests do not establish broker correctness or authorize execution.
