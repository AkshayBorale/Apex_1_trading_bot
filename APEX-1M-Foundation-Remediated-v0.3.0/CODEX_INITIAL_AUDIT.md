<!-- HISTORICAL: Historical audit artifact; superseded by REVISION_4_2_INITIAL_AUDIT.md. -->

# APEX-1M Independent Initial Audit

**Audit date:** 2026-11-24 (client timezone Asia/Kolkata)  
**Baseline:** `/Users/akshayborale/Documents/APEX-1M-Foundation-Patched.zip`  
**Audited workspace:** `/Users/akshayborale/Documents/apex-1m`  
**ZIP SHA-256:** `643b172c48b4246ab47eadd99ba64b15c3cea69c2816316da582ab1afdddefe9`

## Scope and method

Read all Python modules and tests, all audit/report Markdown and text files present in the workspace, enumerated the ZIP contents, compared every application and test Python file in the ZIP against the working tree, ran the current test suite, independently measured isolated core-import RSS on macOS, parsed all Python files with `ast`, and searched application code for order-routing/network APIs and deprecated patterns. No MT5/XM, network, SSH/VPS, Wine, terminal, or baseline EA interaction was performed. No source file was edited.

The eight application/test Python files in the ZIP match the corresponding working-tree files byte-for-byte. The workspace also contains the package marker files. The audit claims in supplied reports were treated as claims and checked independently.

## Verification results

- **Tests:** `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v` — **87 passed, 1 failed** on macOS with Xcode Python 3.9.6 and pytest 8.4.2.
- **Failure:** `tests/test_risk_and_idempotency.py::test_rss_memory_under_120mb` opens `/proc/self/status` unconditionally (around lines 881–955); `/proc` is Linux-only. Thus the reported 88/88 result is not reproducible on this Mac, although the archived report identifies its Linux/Python 3.13 environment.
- **Independent RSS:** fresh Python 3.9.6 process using `-S`, importing `app.config`, `app.models`, `app.db`, `app.symbol_validator`, and `app.risk_engine`, measured via macOS `ps -o rss=`: **15,392 KiB / 15.03 MiB**. This is the observed local process measurement, not a target VPS result.
- **Static syntax:** AST parse passed for all 10 Python files (root, app, and tests).
- **Static search:** no executable `OrderSend`, `order_send`, `WebRequest`, MetaTrader5 import, requests/urllib/socket client, or `datetime.utcnow()` found in `app/`. This confirms absence in this source snapshot only.
- **Test side effect:** the test fixture generated `tests/state/apex-1m.db` and SQLite WAL/SHM artifacts. These are test artifacts, not application source. They were absent from the initial file inventory.

## Findings

| Severity | Location | Finding and impact |
|---|---|---|
| **P0** | `app/symbol_validator.py:25-68`; `app/risk_engine.py:156-160` | Symbol validation checks broker fields but does not restrict `base_currency` to XAU/BTC/ETH or bind the broker properties to the actual symbol being proposed. The validator returns the caller-provided `symbol` and never requires an explicit broker metadata symbol identifier. The risk gate passes `proposal.asset` as the symbol while consuming an independent `broker_properties` mapping. A caller/adapter mismatch (for example, XAU asset with BTC contract/tick properties) can therefore pass and size using the wrong contract economics. Reject unsupported bases and require an exact, broker-supplied symbol identity/base-asset match before sizing. |
| **P1** | `tests/test_risk_and_idempotency.py:881-955` | RSS test is Linux-specific despite a comment claiming macOS unit handling. It fails on the project’s local macOS environment. Use a platform-aware isolated process measurement and test its parsing on macOS and Linux. |
| **P1** | `app/db.py:452-509`, `app/db.py:176-226` | Schema evolution is implemented through repeated introspection/`ALTER TABLE`/table rebuilds, but there is no migration version table or `PRAGMA user_version`, ordered migration registry, or recorded migration result. This does not satisfy the handover’s versioned migration requirement and makes future upgrade/rollback state difficult to audit. |
| **P1** | `app/db.py:594-650` (especially 623-633); regression test `tests/test_apex_remediation_regressions.py:187-202` | `record_closed_trade_outcome()` accepts a `trade_id` that has no corresponding row in `executed_trades`; the concurrent-deal regression test deliberately exercises this orphan path. It can add realized PnL and update the loss streak for a logical trade that the execution ledger never recorded. Require and validate the logical trade’s existence/date/identity, or document and enforce a broker reconciliation path that safely handles legitimate recovered trades. |
| **P1** | `app/config.py:37-44`; `app/risk_engine.py:5-6, 240-242` | Fixed risk and guard limits are ordinary reassignable Python module globals, including imported aliases in `risk_engine`. The “immutable” invariant is not enforced against other in-process modules assigning `app.risk_engine.RISK_FIXED_PERCENT` or related limits. Current source has no ML/strategy module, but the stated non-overridable guarantee is not structurally established for future integrations. |
| **P2** | Project root and ZIP inventory | Handover-required authoritative files are missing: `ARCHITECTURE.md`, `CAPITAL_PROTECTION.md`, `DATABASE_SCHEMA.md`, `CHANGELOG.md`, and `RELEASE_NOTES.md`. `requirements.txt` is also absent. Present reports include `AUDIT_REPORT.md`, `FUNCTION_CALL_MAP.md`, `TEST_REPORT.md`, `SECURITY_SCAN_REPORT.md`, and `PHASE_2_3_BLOCKERS.md`; several overlapping pre/post/final reports create competing summaries. |
| **P2** | `tests/test_risk_and_idempotency.py:200-208`; legacy tests around 560-610 | `test_hmac_key_persistence` contains `assert os.path.exists(key1) or True`, which can never fail. Some legacy risk tests assert only that a decision object exists rather than that unsafe proposals are rejected. Newer regression coverage is stronger, but these weak assertions inflate confidence/count without verifying the named property. |
| **P2** | `app/models.py:120-149` | `ApexPosition` defaults `contract_size` to `0.0`, making its public PnL helpers silently return zero-valued price PnL when broker contract metadata was not attached. `pnl_realized()` estimates the nearer SL/TP outcome rather than reporting an actual realized broker result. Do not use these helpers for daily drawdown/accounting without explicit validated metadata and clearer semantics. |

## Function/call map (observed)

- **Approval:** `app.risk_engine.evaluate_risk_proposal()` is the only exported risk decision API (`risk_engine.__all__`). It checks an already persisted lock, validates required context and snapshots, reads daily state, checks drawdown and persists the sticky lock, enforces trade count/cooldown/concurrency/netting, validates SL/TP and stop distance, then spread and stop-based size. Legacy risk-level names are private disabled stubs.
- **Symbol validation:** `app.symbol_validator.validate_symbol_properties()` is exported and called by the risk gate. Legacy standalone overflow/spread functions raise `NotImplementedError` and are omitted from `__all__`.
- **DB initialization/recovery:** `init_db()` creates schema and runs unversioned compatibility mutations; `reconcile_on_restart()` reads the single daily-state row, pending intents, and open-trade rows. It does not reconcile against a broker (correctly absent in this phase); `broker_trade_date` is optional and omission only marks `needs_daily_reset`.
- **Intent/audit:** `make_intent_id()` → deterministic ID; `insert_intent()` uses `BEGIN IMMEDIATE` plus uniqueness; `log_audit_event()` delegates signing to `config.sign_payload()`.
- **Daily accounting:** `update_daily_equity_only()` updates current equity/floating/lock state and explicitly initializes a new broker date; `record_executed_trade()` idempotently counts logical entries; `record_closed_trade_outcome()` deduplicates deal IDs and aggregates logical outcomes. `update_daily_risk_state()` is a disabled stub.
- **Configuration/security:** `config.get_execution_mode()` defaults to `SHADOW_SIM`; unknown/non-shadow environment values map to `LIVE_BLOCKED`; `is_live_account_blocked()` always returns true; HMAC key/sign/verify are centralized in config.

## Report comparison and disposition

The prior `TEST_REPORT.txt` and Markdown reports describe a Linux/Python 3.13 run with 88 passing tests and 14,148 KiB RSS. The current Mac run confirms 87 tests pass and independently measures 15,392 KiB RSS, but exposes the Linux-only RSS-test failure. The code is byte-identical to the supplied ZIP, so this is a portability defect in the supplied baseline, not an unexplained workspace divergence.

The reports appropriately say that XM metadata, tick-value/commission/swap semantics, broker timestamps, and target VPS RSS remain unverified. Their “offline foundation improved” statement is supported by many passing tests, but **the project is not complete against the handover and is not approved for Phase 2.3**. Resolve the P0 symbol/property binding and P1 accounting/migration/constant-enforcement issues, make RSS verification portable, and add the missing authoritative docs before claiming the handover milestone complete. No broker diagnostic or execution work was started.

## Capital-protection invariant review

| Invariant | Source-level result | Validation / gap |
|---|---|---|
| Fixed risk <= 0.5% | **Implemented in approval calculation, not immutable.** Stop-loss exposure plus supplied round-turn commission is quantized down by volume step. | No isolated rejection test for minimum-lot overflow through `evaluate_risk_proposal()`. The formula has no explicit allowance for expected swap, other fees, or slippage, and broker tick-value units remain unverified. Module-level risk constants can be reassigned in-process. |
| Account-wide daily DD <= 2% | **Implemented fail-closed** from persisted day-start equity versus current equity; lock write is sticky for that broker date. | Requires complete and accurate external equity snapshots. Test covers boundary breach but not independent process restart; reopened SQLite connection is only a persistence simulation. |
| APEX-specific daily DD <= 2% | **Implemented fail-closed** from persisted realized net PnL plus supplied floating net PnL. | Commission/swap/fees must be included exactly once by a future adapter; no XM accounting verification. The tests use synthetic net PnL, not explicit fee/swap components. |
| One open APEX position portfolio-wide | **Implemented** by rejecting when `apex_positions` has at least one row. | Depends on a complete, fresh, correctly classified position snapshot; no adapter validates source/authenticity. Foreign entries included in this list conservatively block, but missing APEX entries could undercount. |
| Five executed logical trades per broker day | **Implemented** by `record_executed_trade()` with execution/trade IDs and persisted count; approval reads the DB count. | Tests exercise the counting API, but not a strict risk-gate rejection after five recorded entries. |
| Three completed net losses => 30-minute cooldown | **State update and approval check exist.** The close ledger changes streak only for a completed logical trade and uses broker timestamp. | No test asserts `evaluate_risk_proposal().approved is False` while persisted `broker_ts < cooldown_until_broker_ts`; legacy tests only assert a non-null decision. Breakeven/profit/streak state tests do not prove the approval gate pauses. |
| Spread/stop <= 20% | **Implemented** in the strict gate using spread divided by absolute entry-to-SL distance. | No test asserts the strict gate rejects an over-limit spread; old model helper tests and the disabled legacy helper do not verify this path. |
| Mandatory SL and TP | **Proposal validation exists:** positive levels, direction ordering, distance consistency, and broker stops level. | No order path exists (as required), so broker-side placement/acceptance is unverified. Tests lack focused rejection assertions for missing/invalid SL/TP directions. |
| No martingale/grid/recovery sizing | **No strategy or execution implementation found.** | Not applicable to this offline foundation; future strategy additions require explicit tests and review. |
| Persistent locks and state | **SQLite state and sticky lock implemented.** WAL/FULL synchronization configured. | No formal, versioned migration framework. Current-day state is a single `id=1` row; restart reconciliation reads local DB only and does not reconcile broker state. |
| Dynamic symbols and supported assets | **Broker fields are validated, but asset binding is incomplete.** | P0 finding above: unsupported base currency and mismatched symbol-to-contract metadata can pass. No dynamic broker symbol discovery exists in this ZIP. |
| Per-instrument stale data | **Snapshot has per-instrument timestamps and thresholds.** | `InstrumentSnapshot.is_stale()` and the risk gate apply the same 15/20 second threshold to the completed M1 bar and the tick. The contract does not define whether `completed_m1_bar_broker_ts` means bar open time or completion time. If supplied as the usual M1 bar timestamp (bar open), a closed bar is already roughly one minute old at completion and valid inputs will be rejected. Define timestamp semantics and separate tick-age and bar-advance rules; add boundary tests across an M1 transition. |
| REAL account blocked / SHADOW_SIM default | **Current source is structurally non-executing:** no routing module exists; config defaults to SHADOW_SIM and always reports LIVE blocked; risk gate rejects REAL. | This is source-snapshot assurance, not a future execution guarantee. Any adapter must retain independent account-mode rejection and require explicit phase authorization. |
| HMAC audit | **Canonical HMAC sign/verify implementation and restrictive key file mode are present.** | A per-row HMAC detects payload modification when verified, but the SQLite table is not append-only and has no tamper-evident chain/external anchor; deletion/reordering is not detected by current code. The audit says “immutable” more strongly than implemented. |

## Additional test and security gaps

- `test_risk_and_idempotency.py::test_rss_memory_under_120mb` contains the platform blocker detailed above. Its Darwin conversion branch cannot run because the child always reads `/proc`.
- `test_hmac_key_persistence` uses `assert os.path.exists(key1) or True`; it never fails. `test_pytest_imports_work` similarly ends with unconditional `assert True` after imports.
- Legacy risk tests for normal approval, drawdown, concurrency, netting, cooldown, and cooldown expiry often assert only `decision is not None`; they do not prove the decision blocks/approves as named. Newer tests cover some paths, but not spread, actual cooldown gate, or minimum-lot rejection through the strict approval API.
- No hostile/malformed `SymbolSpec` identity-binding test exists, no test for unsupported base currency acceptance, and no independent healthy-symbol-vs-stale-symbol scheduling test exists (there is no scheduler/adapter in source).
- No test asserts commissions, swaps, and fees are included exactly once in both risk sizing and daily PnL. The code documents them as caller responsibility.
- Python `__all__` restricts star-import exports; it is not a security boundary. Current disabled legacy helpers raise `NotImplementedError`, which is useful defense, but module globals/constants remain mutable.
- HMAC key is stored on the same host as the DB. This is acceptable for local integrity checks against accidental edits, but does not protect against a host-level attacker with access to both key and database.

## Exact reproduction commands

Commands run against the source tree whose application/test Python files were byte-compared to the ZIP:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v
```

Result on this Mac: **87 passed, 1 failed** (the Linux-only `/proc` RSS test).

```sh
python3 -B -c 'import pathlib; fs=sorted([*pathlib.Path(".").glob("*.py"),*pathlib.Path("app").glob("*.py"),*pathlib.Path("tests").glob("*.py")]); [compile(p.read_text(),str(p),"exec") for p in fs]; print("compile(source) PASS:",len(fs),"files")'
```

Result: `compile(source) PASS: 10 files`.

```sh
python3 -S -c 'import os,subprocess,sys; import app.config,app.models,app.db,app.symbol_validator,app.risk_engine; n=int(subprocess.check_output(["ps","-o","rss=","-p",str(os.getpid())],text=True).strip()); print("RSS_KIB="+str(n)); print("RSS_MIB="+str(round(n/1024,2))); print("PLATFORM="+sys.platform); print("PYTHON="+sys.version.split()[0])'
```

Result: `RSS_KIB=15392`, `RSS_MIB=15.03`, `PLATFORM=darwin`, `PYTHON=3.9.6`.

Static source search performed:

```sh
rg -n -i 'ordersend|order_send|webrequest|requests\\.|urllib|socket|MetaTrader5|PAPER_TRADING|GOLD_CONTRACT_SIZE|datetime\\.utcnow|time\\.time\\(' app tests
```

Application-source result: no broker/network/order-routing implementation found. Matches for `time.time()` are in tests.

## Prioritized remediation before closing the offline milestone

1. **P0 — Bind asset to instrument metadata.** Require supported base assets and an explicit broker-returned symbol identifier that matches the selected tradable symbol; reject unknown or mismatched contracts before risk sizing.
2. **P1 — Establish versioned, transactional schema migrations.** Add a schema version and ordered/idempotent migrations with preservation/rollback evidence; do not rely on opportunistic column mutation during ordinary initialization.
3. **P1 — Bind close deals to logical executions.** Validate `trade_id`, date, and execution/deal relationship before changing realized PnL or streak; specify a safe, idempotent broker-recovery path.
4. **P1 — Make the risk limit source resistant to policy mutation.** Keep policy/strategy inputs separate from risk authority and test attempts to alter the effective limit values; do not describe reassignable module globals as immutable.
5. **P1 — Make RSS test portable.** Measure isolated process RSS with platform-specific mechanisms and correct units; test both parsing branches. Preserve the measured Mac result separately from Linux/VPS benchmarks.
6. **P1 — Define timestamp semantics and test actual approval rejection.** Separate tick age from completed-bar progression; add strict approval tests for stale tick, stale/missing bar, cooldown, spread, minimum-lot overflow, trade cap, and SL/TP rejection.
7. **P1 — Define risk-cost accounting.** Specify treatment of round-turn commission, swap, fees, and expected slippage in the per-trade budget and daily net PnL, with exact-once tests.
8. **P2 — Complete authoritative documentation and remove vacuous tests.** Add the missing architecture, capital protection, schema, changelog, and release-notes documents; make persistence and HMAC tests assert meaningful outcomes.
9. **Phase 2.3 remains blocked.** Only after the offline findings are resolved and independently retested should a strictly read-only XM metadata diagnostic be prepared. No broker connection or execution is authorized by this audit.

## Final decision

**FAIL for the requested 88/88 validation on this Mac. BLOCKED for closing the offline foundation and for Phase 2.3.** The exact ZIP’s source parses and the independently measured local import RSS is well below 120 MiB, but the included test suite is not portable to macOS, the P0 asset/contract binding defect is confirmed, and P1 accounting, migration, risk-limit hardening, and missing approval-path tests remain open. This is an audit-only result; no source or execution code was changed.
