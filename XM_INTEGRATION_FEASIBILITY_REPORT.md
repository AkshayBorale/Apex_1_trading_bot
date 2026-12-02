# XM Integration Feasibility Report — APEX-1M (Revision 4)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `3ecfd5dc9e23e578695a20d0e4bd8d8527ffc122`).
**Scope:** Read-only architecture audit — feasibility of adding an isolated XM MT5 Demo adapter. No implementation. No XM/MT5 connection. No credentials. No demo/live login. No OrderSend. No live execution.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified.
**Validation performed:** source paths checked against the repository tree; CI workflow is `.github/workflows/apex-offline-quality.yml` (working directory `APEX-1M-Foundation-Remediated-v0.3.0`); `requirements-ci.txt` pins pytest==8.4.2. Compileall + static_audit run green on the untouched source tree (see Validation section). Revision 4 is documentation-only; no source-code path was added, removed, or altered. All Markdown tables repaired (R4-04).

---

## 1. Executive verdict

XM MT5 integration is **feasible only as a terminal-centric bridge**, not as a direct broker-native Python API.

| Area | Finding |
|------|---------|
| Native XM API | XM does not publish a native Python/REST/FIX trading API. The supported automation surface is MetaTrader 4/5. |
| Python integration path | The MetaTrader5 Python package (`pip install MetaTrader5`) is the documented Python integration path. It is **not** a stateless client to XM's servers. It is an inter-process bridge into a **locally installed, logged-in MetaTrader 5 desktop terminal**, and that terminal maintains the authenticated session with XM's MT5 trade server. |
| How Python calls work | Python calls (`initialize()`, `symbol_info_tick()`, `order_send()`, `positions_get()`, etc.) ask the local terminal for data or ask it to transmit a request to XM. |
| Infrastructure implication | An XM Demo adapter requires a dedicated host running the XM MT5 terminal, logged into the demo account, with AutoTrading enabled. Python cannot run headless against XM without that terminal. This is the single largest feasibility constraint and must be treated as infrastructure, not application code. |

**Execution-mode correction (Revision 2, retained in Revision 4):** SHADOW_SIM is offline simulation only (`app/config.py` `ExecutionMode.SHADOW_SIM`; the enum contains only `SHADOW_SIM` and `LIVE_BLOCKED`). XM Demo execution must **not** be classified as SHADOW_SIM, and must not be implemented inside the SHADOW_SIM path. This report proposes a separate, explicit, fail-closed **Demo execution mode** with its own authorization boundary (see Finding FND-01 in `XM_ARCHITECTURE_REVIEW_RESOLUTION.md`, and R3-04/R4-02 in `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md`/`_REV4.md`). The adapter remains unbuilt and inactive; no code change is proposed in this revision.

**SHADOW_SIM boundary:** Any future XM Demo execution path would sit behind the fail-closed risk gate (`app/risk_engine.py`), use Magic 2002 only, be gated behind independent authorization (currently not granted), and leave Magic 1001 (baseline/foreign) untouched and SHADOW_SIM unmodified.

---

## 2. Integration-mechanism findings

| Area | Mechanism | XM-specific notes | Evidence label | Verification status | Caveats |
|------|-----------|-------------------|----------------|---------------------|---------|
| Supported MT5 integration mechanisms | MetaTrader5 Python package (official MetaQuotes bridge); MQL5 Expert Advisors; WebTerminal | XM's official MT5 page confirms EA/MQL5 support and multi-asset positioning; no native Python/REST API at XM | official-XM-docs (MetaQuotes); XM confirms platform/EA support, not Python | documented | Python package is not a broker API; it automates a local MT5 terminal session |
| Python package architecture | Python -> local IPC -> MetaTrader 5 desktop terminal -> XM trade server | Terminal — not Python — authenticates with XM; terminal holds selected account, server, Market Watch, history, trade permissions | MetaQuotes-docs | documented | Terminal must be installed, running, and logged in before Python can do anything |
| Ubuntu / Wine compatibility | MT5 terminal is Windows-native (metatrader.exe/metatrader64.exe); no official Linux client | APEX-1M runs on macOS/Linux; a Demo adapter host would need Windows or Wine | secondary/third-party | untested-by-project | No official Wine statement from XM/MetaQuotes; treat host OS as unresolved |
| Python integration feasibility (XM) | `pip install MetaTrader5`; `initialize()`/`login()`/`shutdown()`/`version()` | Feasible in principle on a Windows host with XM MT5 terminal installed; XM-specific server/login from welcome email/Members Area | MetaQuotes-docs; secondary | inferred | XM does not document Python integration; only MT5 platform/EA support |
| Authentication & session management | Account login number + trading password + server name, configured in the terminal; terminal-managed session | XM: login via terminal connection dialog; server name and credentials from XM onboarding/welcome email; demo accounts offered | MetaQuotes-docs + XM Help Center | documented-for-platform | Password/credentials must never be logged; session identity must be verified against the configured demo account at startup |
| Market data retrieval | `symbol_info_tick()`, `symbol_info()`, `copy_rates_from*()`, `copy_rates_range()`, `copy_ticks_from*()` | Symbol names may carry account-type suffixes (`GOLD`, `GOLDmicro`, `GOLD#`; BTCUSD; ETHUSD/ETHUSD#) — must be resolved per account | MetaQuotes-docs; XM research (secondary) | symbol-names-demo-verify | Terminal must have symbols in Market Watch; tick/candle freshness governed by APEX staleness policy (XAU 20s, BTC/ETH 15s, M1 bar 90s) |
| Order execution | `order_send()` with `TRADE_ACTION_DEAL`; order types; filling types (FILL/FOK/IOC/RETURN); return codes | XM execution policy claims no requotes/rejections and 99.7% of orders <66ms during major news (XM publication) — operating assumption, not a guarantee | MetaQuotes-docs; XM-publication-claim | assumption-not-guarantee | Return codes/retries must be handled; slippage, liquidity holes, broker latency cannot be inferred offline (blocker B-20) |
| SL/TP modification | `order_send()` with `TRADE_ACTION_SLTP` (modify SL/TP of an open position/ticket) | Mandatory broker-side SL and TP is an APEX invariant; SL/TP must respect broker `STOPS_LEVEL` and tick grid | MetaQuotes-docs | documented-for-platform | SL/TP geometry and stop level validated per symbol by risk engine; gold stop level requires demo verification |
| Position monitoring | `positions_get()`, `position_get_by_ticket()` | APEX positions carry Magic=2002; foreign/baseline positions (Magic 1001) isolated and never touched by the adapter | MetaQuotes-docs | documented-for-platform | Magic-number isolation is an APEX invariant; adapter filters by magic |
| Closing orders | `order_send()` `TRADE_ACTION_DEAL` opposite volume on same position; or `close_by` | Full/partial close handling; partial closes are not settled outcomes in APEX (unresolved partial closes block new entries) | MetaQuotes-docs | documented-for-platform | Partial-fill semantics and realized PnL attribution require broker-sample review (blocker B-4) |
| Account history & reconciliation | `history_deals_get()`, `history_orders_get()`, `account_info()` (equity, balance, margin, free_margin), `terminal_info()` | Used for restart reconciliation and trade reconciliation; broker date must derive from verified broker timestamps, never caller string | MetaQuotes-docs | documented-for-platform | `reconciliation_reference` checks a caller string only — not authenticated evidence (blocker B-5); day-start denominators caller-supplied (blocker B-6); MT5 order/deal correlation fields require Demo verification (R3-02/R4-02) |

### Sources (integration mechanics)

| # | Source | URL | Evidence label | What it provided |
|---|--------|-----|----------------|------------------|
| 1 | MetaQuotes — Python Integration (MQL5 Reference) | https://www.mql5.com/en/docs/python_metatrader5 | MetaQuotes-docs | `initialize`/`login`/`shutdown`/`version`; Python -> local MT5 terminal -> broker server architecture |
| 2 | MetaQuotes — MqlTick structure | https://www.mql5.com/en/docs/constants/structures/mqltick | MetaQuotes-docs | Tick fields `time`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags`, `volume_real`; no unique per-tick sequence (R3-05) |
| 3 | MetaQuotes — symbol_info_tick (Python) | https://www.mql5.com/en/docs/python_metatrader5/mt5symbolinfotick_py | MetaQuotes-docs | `symbol_info_tick()` returns Tick(time, bid, ask, last, volume, time_msc, flags, volume_real) |
| 4 | MetaQuotes — copy_ticks_from / copy_ticks_range (Python) | https://www.mql5.com/en/docs/python_metatrader5/mt5copyticksfrom_py | MetaQuotes-docs | Tick history arrays; columns time, bid, ask, last, flags (+ volume/time_msc/volume_real per examples); no monotonic per-tick ID |
| 5 | MetaQuotes — MqlTradeRequest / MqlTradeResult / OrderSend | https://www.mql5.com/en/docs/constants/structures/mqltraderequest ; https://www.mql5.com/en/docs/constants/structures/mqltraderesult ; https://www.mql5.com/en/docs/trading/ordersend | MetaQuotes-docs | Request has no client intent ID field (comment/magic only); result has broker ticket/deal/order and terminal `request_id` held in terminal memory; `true` means accepted for processing, not necessarily filled |
| 6 | MetaQuotes — CopyTicks book (tick-base synchronization caveats) | https://www.mql5.com/en/book/applications/timeseries/timeseries_ticks_mqltick | MetaQuotes-docs | Several ticks can share one timestamp; dedup caveats; tick base synchronization from trade server (R3-05) |
| 7 | ForexTradeLab — Python MT5 Broker Setup Guide (2026) | https://forextradelab.com/blog/python-mt5-broker-setup-guide/ | secondary | Terminal-centric model; prerequisites; demo-first; health probe |
| 8 | UMA Technology — XM API Access: What You Need to Know | https://umatechnology.org/xm-api-access-what-you-need-to-know | secondary | XM MT5 page confirms EA support; Python bridge terminal-attached, not stateless |
| 9 | UMA Technology — Building a Python Bot for XM Trading | https://umatechnology.org/building-a-python-bot-for-xm-trading | secondary | Demo as systems test; reconnect, account-state confirmation, reconciliation, duplicate-execution avoidance |
| 10 | UMA Technology — XM MT5 Python Package Quickstart | https://umatechnology.org/xm-mt5-python-package-quickstart | secondary | Progressive rollout stages; terminal host bootstrap; health probe fails fast on wrong server/login |
| 11 | XM — Trading Platforms (Help Center) | https://www.xm.com/help-center/trading-platforms | official-XM-docs | Demo accounts exist; MT4/MT5 platforms; server time GMT+2 winter / GMT+3 summer; suffixes by account type |
| 12 | Trading-Strategies.Academy — Does Python Trading Support XM Broker? | https://trading-strategies.academy/archives/850 | secondary | XM has no native Python API; MetaTrader5 package is the route |

---

## 3. Revision-4 finding register (architecture review corrections)

Each finding below is specified completely in `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` (Revision 2 record), `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` (Revision 3), and/or `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` (Revision 4 corrections: original defect, exact correction, relevant files, evidence, remaining uncertainties, required future changes, acceptance criteria, open blockers). Short reference here:

| ID | Area | Summary | Primary report |
|----|------|---------|----------------|
| FND-01 | Execution-mode architecture | No DEMO execution mode exists; `ExecutionMode` = SHADOW_SIM/LIVE_BLOCKED only. Demo execution must not be classified as SHADOW_SIM. | This report, §1; `XM_ADAPTER_ARCHITECTURE.md` §1, §4 |
| FND-02 | Broker evidence | Restart reconciliation trusts a caller `reconciliation_reference` string; no authenticated broker evidence (B-5). | `XM_ADAPTER_ARCHITECTURE.md` §1, §6; Feature Matrix F-8, R-6 |
| FND-03 | Broker evidence | Day-start drawdown denominators are caller-supplied, not broker-authoritative (B-6). | `XM_ADAPTER_ARCHITECTURE.md` §1; Feature Matrix S-6 |
| FND-04 | Broker evidence | `broker_trade_date` is a caller-supplied string validated for format only (B-18). | `XM_ADAPTER_ARCHITECTURE.md` §1; Feature Matrix R-6 |
| FND-05 | Broker evidence | Authoritative broker evidence set (equity, date, positions, orders, deals, absent-order confirmation) undefined for Demo mode. | `XM_ADAPTER_ARCHITECTURE.md` §1–3 |
| FND-06 | Reservation & lifecycle | DB `position_reservations` allows only `reserved`/`submitted`/`open`; no rejected/partially filled/closed/unknown states; two lifecycles (reservations vs `order_intents`) unreconciled. **Revision 4 correction:** reservation held for entire open-position life; release only after confirmed final close + reconciliation (R4-01). | `XM_ADAPTER_ARCHITECTURE.md` §6; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` R4-01 |
| FND-07 | Reservation & lifecycle | Crash/network failure behavior at every lifecycle transition undocumented; timeout must never release a possibly submitted order. **Revision 4 correction:** stricter disconnect/reconnect recovery, no blind retry, no automatic resume, stale queued signals expired/discarded (R4-02). | `XM_ADAPTER_ARCHITECTURE.md` §6–7; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` R4-02 |
| FND-08 | Metadata model | `SymbolMetadata` lacks `point`, `stops_level`, `trade_mode` required by `validate_symbol_properties()`. | Symbol Specifications §5; Adapter Architecture §2 |
| FND-09 | Live market data | Replay-oriented ingestion (virtual-time CSV replay, `HistoricalReplay`) is not appropriate for live terminal data. | Adapter Architecture §2–5 |
| FND-10 | Feature completeness | Offline implementation vs operational implementation not distinguished; Demo execution (F-6) entirely missing. | Feature Matrix §8–9 |
| FND-11 | XM claim labeling | XM claims not consistently labeled by evidence class. | Symbol Specifications legend; Feasibility Report §2, §6 sources |
| FND-12 | No hardcoded broker defaults | B-23/B-24 prohibit hardcoded broker symbol metadata; `validate_symbol_properties()` is fail-closed with no defaults. | Symbol Specifications §5; Adapter Architecture §1 |
| **R3-01** | Reservation & lifecycle | Exact ten-event lifecycle documented; schema v8 cannot represent `request_prepared`, `submission_attempted`/`unknown`, `partially_filled`, reservation `rejected`, `reconciled`; future schema/API changes listed, not implemented. | Adapter Architecture §6 |
| **R3-02** | Ambiguous submission & duplicate prevention | Strict recovery policy: `make_intent_id()` before submission; correlation via Magic 2002 + comment + broker ticket/deal/position; MT5 exposes no reliable client-supplied ID across history objects; never blindly retry; retain reservation; stop new entries; reconcile first; evidence required to conclude non-acceptance. | Adapter Architecture §7; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` R3-02 |
| **R3-03** | Broker evidence trust model | Three non-equivalent evidence categories: terminal-returned observation, locally HMAC-captured evidence, independently authenticated broker-origin evidence (none available — B-5/B-6/B-18 retained). `reconciliation_reference` labels but does not authenticate. | Adapter Architecture §1–2; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` R3-03 |
| **R3-04** | Test boundaries | Three separate documented boundaries: SHADOW_SIM tests (existing, unchanged), future DEMO-mode tests (explicit authorization, separate path, risk gate), cross-boundary safety tests (fail-closed). Documented coverage only, not implemented. | Adapter Architecture §8; Demo Plan stage Z/C |
| **R3-05** | Live tick identity | Documented MqlTick fields (`time`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags`, `volume_real`); no guaranteed unique monotonic sequence; composite identity `(source, symbol, time_msc, bid, ask, volume, flags)` with collision limitations; dedupe, out-of-order, gap detection, reconnect, backfill, staleness, strategy-evaluation preconditions. | Adapter Architecture §3; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` R3-05 |
| **R4-01** | Reservation lifetime while position open | Reservation representing an open APEX position held for the entire lifetime of that position; released only after confirmed final close + reconciliation. One-position limit via risk engine `P1`; `release_unsubmitted_reservation()` only on `reserved`. Schema/API gaps documented explicitly. | Adapter Architecture §6; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` R4-01 |
| **R4-02** | Disconnect/reconnect recovery | Stricter, consistent policy: stop new submissions on disconnect; retain all reservations; no blind retry; no release by timeout/missing observation; verify identity/account/server/permissions/health on reconnect; reconcile before new entries; stale queued signals expired/discarded, never auto-replayed. | Adapter Architecture §7; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` R4-02 |
| **R4-03** | Rejected/partially-filled mapping | Detailed per-outcome mapping: logical state, DB state, `order_intents.status`, trade/deal records, exact API, release allowed, restart behavior, schema/API required. Constraints: rejection ≠ proof of no position/deal; partial fill ≠ full fill; partial close ≠ completed trade; caller string ≠ authenticated evidence. | Adapter Architecture §8; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` R4-03 |
| **R4-04** | Markdown table formatting | All tables repaired: valid header, valid separator, consistent column counts, no malformed leading/trailing pipe delimiters. Validated with custom parser (column counts checked). | All reports; validation script |

---

## 4. Feasibility constraints & blockers carried into the architecture

| ID | Constraint | Source in APEX-1M |
|----|-----------|-------------------|
| C-1 | No native XM Python/REST API; integration is via local MT5 terminal only | XM public docs; MetaQuotes Python docs |
| C-2 | MT5 terminal is Windows-native; no official Linux client; Wine unverified | XM/MetaQuotes docs (no Linux client documented) |
| C-3 | Terminal must be running and logged into the demo account before Python can operate | MetaQuotes Python docs |
| C-4 | SHADOW_SIM must not be bypassed or modified; Demo execution is a separate mode, not SHADOW_SIM | `app/config.py` (`ExecutionMode` SHADOW_SIM/LIVE_BLOCKED only); `LIMITATIONS.txt`; `CAPITAL_PROTECTION.md` |
| C-5 | Magic 1001 (baseline/foreign) must not be changed; adapter uses Magic 2002 only | `app/models.py` (`ApexPosition.magic=2002`); `LIMITATIONS.txt` |
| C-6 | Demo execution only; G1 BLOCKED, Phase 2.3 NOT AUTHORIZED; no live execution | `CAPITAL_PROTECTION.md`; `MASTER_BLOCKER_REGISTER.md`; `LIMITATIONS.txt` |
| C-7 | Broker evidence (date, equity, positions, deals, absent-order confirmation) must be broker-authoritative; caller strings/timestamps are not authenticated evidence | `MASTER_BLOCKER_REGISTER.md` B-5, B-6, B-18; `LIMITATIONS.txt` |
| C-8 | Symbol metadata (contract size, tick size/value, volume grid, stop level, trade mode, point) must be read from demo via `validate_symbol_properties()`; never hardcoded | `app/symbol_validator.py` (fail-closed, no defaults); B-23/B-24 |

---

## 5. Open questions requiring XM Demo-account verification

1. Exact demo server name (not derivable from public docs; from welcome email / XM Members Area).
2. Exact tradable symbol strings on the demo server (`GOLD` vs `XAUUSD` for gold; `BTCUSD`; `ETHUSD` vs `ETHUSD#`; suffix depends on account type).
3. Demo account types offered on MT5 (Standard / Ultra Low Standard confirmed to exist; Micro demo not confirmed).
4. Symbol metadata per demo symbol: contract size, min/max lot, volume step, tick size, digits, tick value, stops_level, trade_mode.
5. Typical live spread and swap values (floating; change over time).
6. Dynamic margin tiers and leverage caps for the target entity/account.
7. Wine host feasibility for running the XM MT5 terminal on the APEX host (macOS/Linux).
8. Whether XM MT5 demo allows automated trading / EAs / Python bridge without restriction.
9. **MT5 order/deal correlation guarantees:** whether `comment`, `magic`, broker `ticket`/`deal`/`order`, and terminal `request_id` are preserved across `orders_get`/`history_orders_get`/`history_deals_get`/`positions_get` on the target terminal build — required before the R3-02/R4-02 correlation and recovery policy can be implemented.

---

## 6. Conclusion

XM MT5 Demo integration is **technically feasible via the MetaTrader5 Python package terminal bridge**, but it is **infrastructure-heavy** (Windows/Wine host + always-on logged-in MT5 terminal) and **not authorized to proceed** under the current gates (G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, SHADOW_SIM only).

Revision 4 preserves the Revision 2/3 execution-mode architecture: Demo execution is a separate fail-closed operational mode, not SHADOW_SIM, and is neither implemented nor activated. Revision 4 additionally documents the reservation held for the entire open-position life (R4-01), the stricter disconnect/reconnect recovery policy (R4-02), the detailed rejected/partially-filled mapping (R4-03), and repairs all Markdown tables (R4-04). The correct posture is: preserve all existing SHADOW_SIM functionality, keep the adapter as a future isolated component behind fail-closed risk gating and the Demo authorization boundary, and treat every broker-specific value as requiring XM Demo verification before any adapter code is written (`XM_SYMBOL_SPECIFICATIONS.md`).

---

## 7. Validation

- Source-path verification: every `app/...` reference in this report checked against `APEX-1M-Foundation-Remediated-v0.3.0/app/` (config.py, db.py, risk_engine.py, symbol_validator.py, market_data/models.py, market_data/providers.py, models.py) — all exist as cited. `app/db.py` schema v8 reservation states (`reserved`/`submitted`/`open`), `order_intents.status` (`pending`/`executed`/`rejected`/`expired`), `make_intent_id()`, `release_unsubmitted_reservation()`, `release_reservation_after_reconciliation()`, and `reconcile_on_restart()` were inspected and match the claims in §6 of `XM_ADAPTER_ARCHITECTURE.md`. `app/risk_engine.py` `P1: maximum one APEX position already open` (`max_concurrent_positions == 1`) confirmed at two gate locations.
- CI workflow: `.github/workflows/apex-offline-quality.yml` runs `pytest`, `compileall app tests tools`, `tools/static_audit.py` with `requirements-ci.txt` (pytest==8.4.2) in working directory `APEX-1M-Foundation-Remediated-v0.3.0`.
- Compileall and static_audit executed against the untouched source tree: PASS (docs-only change; no code modified).
- Official MetaQuotes documentation consulted for MT5 tick fields (`MqlTick`, `symbol_info_tick`, `copy_ticks_from`/`copy_ticks_range`), order request/result structures (`MqlTradeRequest`, `MqlTradeResult`, `OrderSend`), and tick-base synchronization caveats. All XM Demo-terminal behavior (symbol strings, metadata values, comment/ticket preservation across history objects, history depth, reconnect behavior) is labeled requiring Demo verification.
- Markdown table validation: all tables in this report pass header/separator/column-count checks (0 errors; see R4-04 and the validation script in `.hermes/cache/scratch/validate_md_tables.py`).
- XM-claim labeling: every source in §2/§6 is labeled official-XM-docs, MetaQuotes-docs, secondary, or demo-only-unverified; Demo-only values are never treated as implementation inputs.
