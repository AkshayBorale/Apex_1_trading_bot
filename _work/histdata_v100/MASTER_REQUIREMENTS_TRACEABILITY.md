# APEX-1M Master Requirements Traceability — Revision 4.3

**Application:** v0.4.0 offline candidate; documentation target Revision 4.3.  
**Status rule:** `Implemented/tested` refers only to existing v0.4.0 code and its synthetic tests. `Design only` is not implementation evidence. All future architecture tests remain `[REQUIRED — NOT EXECUTED]`.

| ID | Requirement | Design/source | v0.4.0 evidence | Status / gap |
|---|---|---|---|---|
| TR-01 | SHADOW_SIM only; REAL rejected | `app/config.py`; part1 §0, §12 | `get_execution_mode`, `account_trade_mode` rejection; existing tests | Implemented/tested in offline baseline; no broker route exists |
| TR-02 | No XM/MT5/network/order send | app source; `tools/static_audit.py`; security report | Static scan and source inspection; no adapter or routing API in app tree | Offline boundary observed; external runtime/DLL audit not performed |
| TR-03 | APEX Magic 2002; baseline Magic 1001 and Magic 0 foreign | `CAPITAL_PROTECTION.md`; part2 §6; part1 §0 | `app/models.py`, `app/risk_engine.py`, tests | Implemented in current code; broker interpretation unverified |
| TR-04 | Per-trade risk ≤0.5% equity, hard-coded | config/risk engine; part2 §6.10 | Existing synthetic size/min-lot tests | Implemented/tested; trusted equity input absent |
| TR-05 | Account-wide daily DD lock 2.0% from broker-day start equity | db/risk engine; part3 §5.1.2 | Synthetic drawdown/lock tests | Formula implemented; broker date/equity/denominator untrusted |
| TR-06 | APEX DD lock 2.0%, realized + floating net, fees/commission/swap once | db/models; part2 §4.5, §6; capital doc | Component reconciliation and drawdown tests | Arithmetic path tested synthetically; broker attribution unverified |
| TR-07 | Locks sticky for broker date and persistent across restart | db; part3 §5.1.2 | Synthetic persistence and rollover tests | Current code only caller-date monotonic; future-date authenticity open B-18 |
| TR-08 | Max one open APEX position across XAU/BTC/ETH | db slot reservation/risk engine | Concurrency reservation tests | Implemented/tested locally; cross-process/OS deployment claims not tested |
| TR-09 | Max five executed logical trades per broker day | db record executed trade | Existing idempotency/cap tests | Implemented/tested locally; broker date trust open |
| TR-10 | Three consecutive net losses → 30-minute global cooldown | db outcome records/risk engine | Existing streak/cooldown/rollover tests | Implemented/tested synthetically; caller P&L/timestamp trust open |
| TR-11 | Spread/stop distance ≤20%; size includes spread/slippage/costs once | risk engine; part2 §6.10 | Existing sizing and spread tests; Decimal docs script | Implemented under v0.4.0 mid-price contract; broker quote mapping unverified |
| TR-12 | Future broker SL and TP mandatory | models/risk engine; capital doc | Existing geometry tests | Implemented/tested; broker-side protection not present in offline app |
| TR-13 | Minimum lot over risk budget is rejected | risk engine | Existing tests | Implemented/tested synthetically |
| TR-14 | No martingale/grid/averaging/recovery sizing | config/strategy boundary | Source review; no strategy engine in tree | No sizing feature observed; future design invariant |
| TR-15 | ML cannot increase risk or override protections | config/risk boundary; part1 §0 | No ML/strategy engine in code | Structural absence in current baseline; future tests required |
| TR-16 | Broker-derived symbol properties; no hardcoded contract/account/suffix assumptions; reconcile tick and contract units | `symbol_validator.py`; part2 §6.3/§6.7 | Validator synthetic tests | Code consumes caller metadata, requires profit currency equal account currency, and does not refuse tick/contract disagreement (B-23/B-24) |
| TR-17 | Netting rejects ambiguous foreign/manual target-symbol positions; hedging isolates Magic 2002 | risk engine; part2 §6 | Existing netting/hedging tests | Implemented on caller-supplied position lists; authenticity/completeness unverified |
| TR-18 | Stale quote/bar/account/position/deal data rejected independently per symbol/type and capture window | config/models/risk engine; part2 §6.5 | Staleness tests | Current API shares account/position timestamps and applies proposal asset threshold; source/surface binding and coherence unverified (B-26) |
| TR-19 | Broker trading date explicit canonical YYYY-MM-DD; no caller future reset | db; part3 §5.1.2 | Date parsing/rollback/rollover tests | Format/rollback tested; date authority and future-date resistance blocked B-18 |
| TR-20 | Idempotency and atomic DB transactions prevent duplicate logical trades | db transaction/migrations | Existing idempotency/concurrency tests | One-file SQLite behavior tested; multi-process target host not tested |
| TR-21 | HMAC-SHA256 audit and secure key custody | config/db; architecture | HMAC tests; local `0600` key test | Local integrity mechanism tested; chmod failure on key directory is swallowed; ownership/symlink, hostile owner/tail deletion, independent custody/anchor remain unproven B-8/B-25 |
| TR-22 | Reservation evidence authentic, account/broker/intent/position/deal/time bound, complete, non-replayed and restart-verifiable | part2 §4.5; capital doc | Current API only checks reference string; existing tests do not authenticate it | Not satisfied; critical implementation blocker B-5/B-17 |
| TR-23 | Day-start/current equity and account/APEX DD sourced from consistent authoritative evidence | part2 §4.5; capital doc | Caller snapshot arguments; synthetic tests | Not satisfied; critical blocker B-6 |
| TR-24 | Costs unit-tagged, dual-path consistency, conversions once, unknown != zero | part2 §6.10; arithmetic report | Decimal XAU/BTC/ETH fixtures; current runtime separate | Documentation arithmetic verified; runtime uses max rather than mismatch refusal and has no cross-currency FX path; B-3/B-4/B-13/B-23/B-24 |
| TR-25 | Statistical >1× suspends symbol immediately; >2× escalates; no rolling exception | part2 §6.10.4–.5 | No runtime cost monitor in app | Design only; calibration and implementation unverified B-12/B-13 |
| TR-26 | Contractual limits rejected independently of statistical allowances | part2 §6.10.5 | No broker costs in runtime | Design only; broker contract evidence open B-4 |
| TR-27 | Research/OOS/holdout separate; prevent look-ahead, survivorship, selection/multiple testing | part2 §7.4; part3 §9 | No research engine/data in code | Design only; datasets/access controls/thresholds open B-10/B-12/B-19 |
| TR-28 | Regime, parameter stability, sample size, cross-asset correlation and sensitivity gates | part3 §9 | No strategy implementation | Design only; owner decisions/data open B-12/B-19 |
| TR-29 | Virtual fill quality accounts for bid/ask, slippage, gaps, partials, stale/missing ticks, stop-first ambiguity | part2 §8 | No virtual execution engine | Design only; queue/requote/latency are explicitly outside scope; B-20 |
| TR-30 | Three DBs with exact sole writers and read-only research/API | part1 §3.2; part3 §5.1.1 | Current baseline uses one DB | Design only; OS ACL/concurrency proof open B-14/B-16 |
| TR-31 | SQLite WAL/foreign keys, transaction boundaries and crash recovery validated on target host | part2 §5; part3 §5.1/§5.8 | Current local baseline has hardened factory | Current one-file behavior tested; future topology and host behavior open B-11/B-15/B-16 |
| TR-32 | Coordinated backup, external manifest, SHA/HMAC, staging, one pointer, restore/replay protection | part3 §5.8 | No backup implementation/drill | Design only; open B-11/B-15 |
| TR-33 | Restore/startup preserves lock and reconciles open state without unsafe release | part3 §5.1.2, §5.8 | Local restart state code and synthetic tests | Authentic broker reconciliation and backup restore blocked B-5/B-15/B-18 |
| TR-34 | Security: no unsafe network/shell/dynamic execution/deserialization/secrets/path traversal | app/tools source inspection, static audit | Offline static scan and explicit review command in verification report | No prohibited app call found in reviewed files; external SAST, dependency/key custody review open B-8 |
| TR-35 | Revision, source-of-truth, blockers, decisions and package hashes traceable | this master package, manifest and docs auditor | Documentation checks and SHA manifests | Revision 4.3 docs/package checks only; no technical blocker closed |

## Capital-protection status

The existing code/tests cover many fixed numeric rules, but do not establish broker trust or target-host enforcement. The critical untrusted inputs are explicit in TR-05…TR-07 and TR-17…TR-23. Any future implementation must preserve every limit as a hard-coded invariant and test the rejection path with malformed, stale, substituted, inconsistent, incomplete, future and replayed evidence. No invariant is relaxed by this audit.
