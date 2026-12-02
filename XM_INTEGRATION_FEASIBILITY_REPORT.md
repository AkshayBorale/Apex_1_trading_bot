# XM Integration Feasibility Report — APEX-1M (Revision 2)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `db1565e`, "docs: add XM MT5 Demo feasibility audit reports").
**Scope:** Read-only architecture audit — feasibility of adding an isolated XM MT5 Demo adapter. No implementation. No XM/MT5 connection. No credentials. No demo/live login. No OrderSend. No live execution.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified.
**Validation performed:** source paths checked against the repository tree; CI workflow is `.github/workflows/apex-offline-quality.yml` (working directory `APEX-1M-Foundation-Remediated-v0.3.0`); `requirements-ci.txt` pins pytest==8.4.2. Compileall + static_audit run green on the untouched source tree (see Validation section).

---

## 1. Executive verdict

XM MT5 integration is **feasible only as a terminal-centric bridge**, not as a direct broker-native Python API.

- XM does not publish a native Python/REST/FIX trading API. The supported automation surface is MetaTrader 4/5.
- The MetaTrader5 Python package (`pip install MetaTrader5`) is the documented Python integration path. It is **not** a stateless client to XM's servers. It is an inter-process bridge into a **locally installed, logged-in MetaTrader 5 desktop terminal**, and that terminal maintains the authenticated session with XM's MT5 trade server.
- Python calls (`initialize()`, `symbol_info_tick()`, `order_send()`, `positions_get()`, etc.) ask the local terminal for data or ask it to transmit a request to XM.
- **Implication:** an XM Demo adapter requires a dedicated host running the XM MT5 terminal, logged into the demo account, with AutoTrading enabled. Python cannot run headless against XM without that terminal. This is the single largest feasibility constraint and must be treated as infrastructure, not application code.

**Execution-mode correction (Revision 2):** SHADOW_SIM is offline simulation only (`app/config.py` `ExecutionMode.SHADOW_SIM`; the enum contains only `SHADOW_SIM` and `LIVE_BLOCKED`). XM Demo execution must **not** be classified as SHADOW_SIM, and must not be implemented inside the SHADOW_SIM path. This report proposes a separate, explicit, fail-closed **Demo execution mode** with its own authorization boundary (see Finding FND-01 in `XM_ARCHITECTURE_REVIEW_RESOLUTION.md`). The adapter remains unbuilt and inactive; no code change is proposed in this revision.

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
| Account history & reconciliation | `history_deals_get()`, `history_orders_get()`, `account_info()` (equity, balance, margin, free_margin), `terminal_info()` | Used for restart reconciliation and trade reconciliation; broker date must derive from verified broker timestamps, never caller string | MetaQuotes-docs | documented-for-platform | `reconciliation_reference` checks a caller string only — not authenticated evidence (blocker B-5); day-start denominators caller-supplied (blocker B-6) |

### Sources (integration mechanics)

| # | Source | URL | Evidence label | What it provided |
|---|--------|-----|----------------|------------------|
| 1 | MetaQuotes — Python Integration (MQL5 Reference) | https://www.mql5.com/en/docs/python_metatrader5 | MetaQuotes-docs | `initialize`/`login`/`shutdown`/`version`; Python -> local MT5 terminal -> broker server architecture |
| 2 | ForexTradeLab — Python MT5 Broker Setup Guide (2026) | https://forextradelab.com/blog/python-mt5-broker-setup-guide/ | secondary | Terminal-centric model; prerequisites; demo-first; health probe |
| 3 | UMA Technology — XM API Access: What You Need to Know | https://umatechnology.org/xm-api-access-what-you-need-to-know | secondary | XM MT5 page confirms EA support; Python bridge terminal-attached, not stateless |
| 4 | UMA Technology — Building a Python Bot for XM Trading | https://umatechnology.org/building-a-python-bot-for-xm-trading | secondary | Demo as systems test; reconnect, account-state confirmation, reconciliation, duplicate-execution avoidance |
| 5 | UMA Technology — XM MT5 Python Package Quickstart | https://umatechnology.org/xm-mt5-python-package-quickstart | secondary | Progressive rollout stages; terminal host bootstrap; health probe fails fast on wrong server/login |
| 6 | XM — Trading Platforms (Help Center) | https://www.xm.com/help-center/trading-platforms | official-XM-docs | Demo accounts exist; MT4/MT5 platforms; server time GMT+2 winter / GMT+3 summer; suffixes by account type |
| 7 | Trading-Strategies.Academy — Does Python Trading Support XM Broker? | https://trading-strategies.academy/archives/850 | secondary | XM has no native Python API; MetaTrader5 package is the route |

---

## 3. Revision-2 finding register (architecture review corrections)

Each finding below is specified completely in `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` (original issue, proposed resolution, relevant files, dependencies, risks, remaining approval requirements). Short reference here:

| ID | Area | Summary | Primary report |
|----|------|---------|----------------|
| FND-01 | Execution-mode architecture | No DEMO execution mode exists; `ExecutionMode` = SHADOW_SIM/LIVE_BLOCKED only. Demo execution must not be classified as SHADOW_SIM. | This report, §4; Adapter Architecture §4 |
| FND-02 | Broker evidence | Restart reconciliation trusts a caller `reconciliation_reference` string; no authenticated broker evidence (B-5). | Adapter Architecture §2; Feature Matrix F-8 |
| FND-03 | Broker evidence | Day-start drawdown denominators are caller-supplied, not broker-authoritative (B-6). | Adapter Architecture §2; Feature Matrix S-6 |
| FND-04 | Broker evidence | `broker_trade_date` is a caller-supplied string validated for format only (B-18). | Adapter Architecture §2; Feature Matrix R-6 |
| FND-05 | Broker evidence | Authoritative broker evidence set (equity, date, positions, orders, deals, absent-order confirmation) undefined for Demo mode. | Adapter Architecture §2–3 |
| FND-06 | Reservation & lifecycle | DB `position_reservations` allows only `reserved`/`submitted`/`open`; no rejected/partially filled/closed/unknown states; two lifecycles (reservations vs `order_intents`) unreconciled. | Adapter Architecture §3 |
| FND-07 | Reservation & lifecycle | Crash/network failure behavior at every lifecycle transition undocumented; timeout must never release a possibly submitted order. | Adapter Architecture §6 |
| FND-08 | Metadata model | `SymbolMetadata` lacks `point`, `stops_level`, `trade_mode`, `currency_profit` required by `validate_symbol_properties()`. | Symbol Specifications §5; Adapter Architecture §2 |
| FND-09 | Live market data | Replay-oriented ingestion (virtual-time CSV replay, `HistoricalReplay`) is not appropriate for live terminal data. | Adapter Architecture §2–5 |
| FND-10 | Feature completeness | Offline implementation vs operational implementation not distinguished; Demo execution (F-6) entirely missing. | Feature Matrix §8–9 |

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
2. Exact tradable symbol strings on the demo server (`GOLD` vs `XAUUSD`; `ETHUSD` vs `ETHUSD#`; suffix depends on account type).
3. Demo account types offered on MT5 (Standard / Ultra Low Standard confirmed to exist; Micro demo not confirmed).
4. Symbol metadata per demo symbol: contract size, min/max lot, volume step, tick size, digits, tick value, stops_level, trade_mode.
5. Typical live spread and swap values (floating; change over time).
6. Dynamic margin tiers and leverage caps for the target entity/account.
7. Wine host feasibility for running the XM MT5 terminal on the APEX host (macOS/Linux).
8. Whether XM MT5 demo allows automated trading / EAs / Python bridge without restriction.

---

## 6. Conclusion

XM MT5 Demo integration is **technically feasible via the MetaTrader5 Python package terminal bridge**, but it is **infrastructure-heavy** (Windows/Wine host + always-on logged-in MT5 terminal) and **not authorized to proceed** under the current gates (G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, SHADOW_SIM only).

Revision 2 corrects the execution-mode architecture: Demo execution is a separate fail-closed operational mode, not SHADOW_SIM, and is neither implemented nor activated. The correct posture is: preserve all existing SHADOW_SIM functionality, keep the adapter as a future isolated component behind fail-closed risk gating and the Demo authorization boundary, and treat every broker-specific value as requiring XM Demo verification before any adapter code is written (`XM_SYMBOL_SPECIFICATIONS.md`).

---

## 7. Validation

- Source-path verification: every `app/...` reference in this report checked against `APEX-1M-Foundation-Remediated-v0.3.0/app/` (config.py, db.py, risk_engine.py, symbol_validator.py, market_data/models.py, market_data/providers.py, models.py) — all exist as cited.
- CI workflow: `.github/workflows/apex-offline-quality.yml` runs `pytest`, `compileall app tests tools`, `tools/static_audit.py` with `requirements-ci.txt` (pytest==8.4.2) in working directory `APEX-1M-Foundation-Remediated-v0.3.0`.
- Compileall and static_audit executed against the untouched source tree: PASS (no code was changed in this revision; docs-only change).
- XM-claim labeling: every source in §2/§6 is labeled official-XM-docs, MetaQuotes-docs, secondary, or demo-only-unverified; Demo-only values are never treated as implementation inputs.