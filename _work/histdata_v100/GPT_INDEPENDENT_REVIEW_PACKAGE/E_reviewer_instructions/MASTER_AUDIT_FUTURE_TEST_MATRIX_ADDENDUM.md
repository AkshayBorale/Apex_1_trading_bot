# Revision 4.3 Audit Test Addendum — Design Tests Only

All cases below are `[REQUIRED — NOT EXECUTED]`. They extend the earlier 64-case `FUTURE_ARCHITECTURE_TEST_MATRIX.md`; none of the earlier 64 tests were executed by this task. These cases require an authorized future implementation and suitable isolated fixtures. They are not permission to implement, connect to a broker or progress G1/Phase 2.3.

| ID | Scenario | Required setup/action | Expected result | Status |
|---|---|---|---|---|
| TRUST-01 | Empty reconciliation string | Attempt dispatched reservation release with empty reference | Reject; claim remains; rejection audited | [REQUIRED — NOT EXECUTED] |
| TRUST-02 | Non-empty fabricated reference | Supply arbitrary non-empty reference with no stored verified evidence | Reject; claim remains | [REQUIRED — NOT EXECUTED] |
| TRUST-03 | Evidence account/broker mismatch | Signed capture belongs to different login/server/broker | Reject; no state mutation | [REQUIRED — NOT EXECUTED] |
| TRUST-04 | Evidence intent/ticket mismatch | Valid capture does not cover this intent/order/position/deal | Reject release and audit substitution | [REQUIRED — NOT EXECUTED] |
| TRUST-05 | Incomplete history pagination | Omission/unknown page or truncated query window | No absence proof; reservation remains | [REQUIRED — NOT EXECUTED] |
| TRUST-06 | Replay same sequence with changed bytes | Reuse prior sequence/nonce and alter capture | Reject; high-water mark unchanged | [REQUIRED — NOT EXECUTED] |
| TRUST-07 | Stale or future account snapshot | Provide over-age or beyond allowed future-skew timestamps | Reject all dependent risk decisions | [REQUIRED — NOT EXECUTED] |
| DATE-01 | Caller future date with empty proof | Submit tomorrow's canonical date to daily-state update | Reject; current lock/counters unchanged | [REQUIRED — NOT EXECUTED] |
| DATE-02 | Caller string as rollover authorization | Skip a trading date using non-empty arbitrary string | Reject; no rollover | [REQUIRED — NOT EXECUTED] |
| DATE-03 | Duplicate sequence, changed broker date | Repeat source sequence with a different date/payload | Reject and audit source inconsistency | [REQUIRED — NOT EXECUTED] |
| DATE-04 | Stale/future server clock | Evidence timestamp violates freshness/future-skew policy | Reject; sticky prior-date lock stays active | [REQUIRED — NOT EXECUTED] |
| DATE-05 | DST/offset disagreement | Broker UTC offset changes inconsistently with approved timezone evidence | Reject rollover and require review | [REQUIRED — NOT EXECUTED] |
| DATE-06 | Weekend/holiday skip without calendar proof | Advance across dates when calendar evidence is absent/stale | Refuse date advancement; do not clear lock | [REQUIRED — NOT EXECUTED] |
| DD-01 | Plausible false caller denominator | Caller supplies day-start equity within 50% band but inconsistent with sealed evidence | Reject; denominator is never caller-selected | [REQUIRED — NOT EXECUTED] |
| DD-02 | Split account/position capture | Account and positions from different windows/sequences | Mark snapshot inconsistent; refuse approval | [REQUIRED — NOT EXECUTED] |
| DD-03 | Unknown commission/swap attribution | Open or closed APEX P&L missing required cost component | Incomplete net attribution; fail closed, never zero-fill | [REQUIRED — NOT EXECUTED] |
| DD-04 | Foreign/manual netting ambiguity | Target symbol position Magic 1001 or 0 on netting account | Reject as foreign/ambiguous | [REQUIRED — NOT EXECUTED] |
| DD-05 | Caller-selected account identity | Supply snapshot from another account with locally valid signature | Reject identity binding | [REQUIRED — NOT EXECUTED] |
| FRESH-01 | Mixed freshness surfaces | Tick is fresh but account/position/deal surface is stale, future-dated or belongs to another capture window | Reject independently; one surface cannot refresh another | [REQUIRED — NOT EXECUTED] |
| WRITER-11 | Non-owner direct WAL/SHM write | Open DB/WAL/SHM and parent directory under each unauthorized service identity | OS denies write; unauthorized service startup refuses | [REQUIRED — NOT EXECUTED] |
| WRITER-12 | Same-identity duplicate writer | Start duplicate designated writer while owner is active | Second process fails closed; no advisory-only bypass | [REQUIRED — NOT EXECUTED] |
| BACKUP-24 | Manifest replaced with new valid local HMAC but wrong trust key | Attempt restore using unknown/revoked key | Restore refuses; active pointer unchanged | [REQUIRED — NOT EXECUTED] |
| BACKUP-25 | Pointer file torn/partial during crash | Inject crash around temp write/replace/flush | Old pointer remains or service refuses; never mixed generation | [REQUIRED — NOT EXECUTED] |
| BACKUP-26 | Restore with lock state omitted | Remove/alter daily-lock or accepted-date high-water data | Integrity/semantic verification refuses activation | [REQUIRED — NOT EXECUTED] |
| BACKUP-27 | Replay an older complete backup generation | Restore backup below recorded externally anchored high-water mark | Reject rollback unless separately authorized recovery decision | [REQUIRED — NOT EXECUTED] |
| COST-19 | ETH tick/contract mismatch | Use `TV=.001 EUR/tick/unit`, `T=.01`, `C=1` | Dual-method mismatch; sizing refused | [REQUIRED — NOT EXECUTED] |
| COST-20 | ETH corrected methods | Use `TV=.01 EUR/tick/unit` with stated fixture | Both price paths €1.00; total $2.02532; ceiling $2.03 | [REQUIRED — NOT EXECUTED] |
| COST-21 | FX conversion applied twice | Feed account-currency cost into converter again | Reject unit mismatch/double conversion | [REQUIRED — NOT EXECUTED] |
| RESEARCH-01 | Tune on future bar | Candidate evaluator attempts same/future cursor data | Access denied; trial invalidated | [REQUIRED — NOT EXECUTED] |
| RESEARCH-02 | Holdout reused after failure | Same family requests a second tuning/selection read | Deny read; mark holdout consumed and candidate rejected | [REQUIRED — NOT EXECUTED] |
| RESEARCH-03 | Best-of-N reporting omits trials | Select top candidate without full trial ledger | Validation result invalid | [REQUIRED — NOT EXECUTED] |
| EXEC-01 | Both SL/TP inside sparse tick gap | Tick sequence is non-contiguous | Stop first; record `AMBIGUITY_STOP_FIRST` and `DATA_GAP` | [REQUIRED — NOT EXECUTED] |
| EXEC-02 | Partial fill/requote omitted | Replay broker-like reject/partial event in simulator | Journal marks unsupported/unknown; no exact-fill claim | [REQUIRED — NOT EXECUTED] |

Total addendum cases: 33. Status count: **33 REQUIRED — NOT EXECUTED**. Combined with the prior 64-case matrix: 97 future architecture cases remain unexecuted.
