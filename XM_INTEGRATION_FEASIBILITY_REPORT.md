# XM Integration Feasibility Report — APEX-1M

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Scope:** Read-only architecture audit — feasibility of adding an isolated XM MT5 Demo adapter.
**Status of this report:** documentation research only. No XM connection, no MT5 connection, no credentials, no demo/live login, no OrderSend, no live execution.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified.

---

## 1. Executive verdict

XM MT5 integration is **feasible only as a terminal-centric bridge**, not as a direct broker-native Python API.

- XM does not publish a native Python/REST/FIX trading API. The supported automation surface is MetaTrader 4/5.
- The MetaTrader5 Python package (`pip install MetaTrader5`) is the documented Python integration path. It is **not** a stateless client to XM's servers. It is an inter-process bridge into a **locally installed, logged-in MetaTrader 5 desktop terminal**, and that terminal maintains the authenticated session with XM's MT5 trade server.
- Python calls (`initialize()`, `symbol_info_tick()`, `order_send()`, `positions_get()`, etc.) ask the local terminal for data or ask it to transmit a request to XM.
- **Implication:** an XM Demo adapter requires a dedicated host running the XM MT5 terminal, logged into the demo account, with AutoTrading enabled. Python cannot run headless against XM without that terminal. This is the single largest feasibility constraint and must be treated as infrastructure, not application code.

**SHADOW_SIM boundary:** This feasibility study does not propose bypassing SHADOW_SIM. Any future XM Demo execution path would sit **behind** the existing SHADOW_SIM execution mode and the fail-closed risk gate (`app/risk_engine.py`), would be gated behind independent authorization (currently not granted), and would use Magic 2002 only. Magic 1001 (baseline/foreign) is protected and must not be modified.

---

## 2. Integration-mechanism findings

| Area | Mechanism | XM-specific notes | Verification status | Caveats |
|------|-----------|-------------------|---------------------|---------|
| Supported MT5 integration mechanisms | MetaTrader5 Python package (official MetaQuotes bridge); MQL5 Expert Advisors; WebTerminal | XM's official MT5 page confirms EA/MQL5 support and multi-asset positioning; no native Python/REST API at XM | documented-by-official-docs (MetaQuotes); XM confirms platform/EA support, not Python | Python package is not a broker API; it automates a local MT5 terminal session |
| Python package architecture | Python -> local IPC -> MetaTrader 5 desktop terminal -> XM trade server | Terminal — not Python — authenticates with XM; terminal holds selected account, server, Market Watch, history, trade permissions | documented-by-official-docs (MetaQuotes Python docs) | Terminal must be installed, running, and logged in before Python can do anything |
| Ubuntu / Wine compatibility | MT5 terminal is Windows-native (metatrader.exe/metatrader64.exe); no official Linux client; Wine support is community/third-party, not documented by MetaQuotes or XM | APEX-1M runs on macOS/Linux; a Demo adapter host would need Windows or Wine (untested by this project) | inferred / assumed-unverified | No official Wine statement from XM/MetaQuotes found; treat host OS as unresolved |
| Python integration feasibility (XM) | `pip install MetaTrader5`; `initialize()`/`login()`/`shutdown()`/`version()` | Feasible in principle on a Windows host with XM MT5 terminal installed; XM-specific server/login from welcome email/Members Area | inferred | XM does not document Python integration; only MT5 platform/EA support |
| Authentication & session management | Account login number + trading password + server name, configured in the terminal; terminal-managed session; Python typically reads `account_info()` / `terminal_info()` after `initialize()`, password usually not passed by Python | XM: login via terminal connection dialog; server name and credentials from XM onboarding/welcome email; demo accounts offered | documented-by-official-docs (MetaQuotes + XM Help Center) | Password/credentials must never be logged; session identity must be verified against the configured demo account at startup |
| Market data retrieval | `symbol_info_tick()`, `symbol_info()`, `copy_rates_from()`/`copy_rates_from_pos()`/`copy_rates_range()`, `copy_ticks_from()`/`copy_ticks_range()` | Symbol names may carry account-type suffixes (`GOLD`, `GOLDmicro`, `GOLD#`; BTCUSD; ETHUSD/ETHUSD#) — must be resolved per account | documented-by-official-docs (MetaQuotes); symbol names from XM research | Terminal must have symbols in Market Watch; tick/candle freshness governed by APEX staleness policy (XAU 20s, BTC/ETH 15s, M1 bar 90s) |
| Order execution | `order_send()` with `TRADE_ACTION_DEAL`; order types (BUY/SELL LIMIT/STOP, etc.); filling types (FILL/FOK/IOC/RETURN); return codes (RETRADE, requote, invalid, etc.) | XM execution policy claims no requotes/rejections and 99.7% of orders <66ms during major news (XM publication) — operating assumption, not a guarantee | documented-by-official-docs (MetaQuotes order model); XM performance claim from XM publication | Return codes/retries must be handled; slippage, liquidity holes, and broker latency cannot be inferred offline (blocker B-20) |
| SL/TP modification | `order_send()` with `TRADE_ACTION_SLTP` (modify SL/TP of an open position/ticket) | Mandatory broker-side SL and TP is an APEX invariant; SL/TP must respect broker `STOPS_LEVEL` and tick grid | documented-by-official-docs (MetaQuotes) | SL/TP geometry and stop-level must be validated per symbol (risk engine does this); gold stop level requires demo verification |
| Position monitoring | `positions_get()`, `position_get_by_ticket()`; `Position` fields (ticket, symbol, type, volume, price_open, sl, tp, profit, magic, time) | APEX positions carry Magic=2002; foreign/baseline positions (Magic 1001) must be isolated and never touched by the adapter | documented-by-official-docs (MetaQuotes) | Magic-number isolation is an APEX invariant; adapter must filter by magic |
| Closing orders | `order_send()` `TRADE_ACTION_DEAL` with opposite volume on the same position; or `close_by` (position close-by) | Full/partial close handling; partial closes are not settled outcomes in APEX (unresolved partial closes block new entries) | documented-by-official-docs (MetaQuotes) | Partial-fill semantics and realized PnL attribution require broker-sample review (blocker B-4) |
| Account history & reconciliation | `history_deals_get()`, `history_orders_get()`, `account_info()` (equity, balance, margin, free_margin), `terminal_info()` | Used for restart reconciliation and trade reconciliation; broker date must derive from verified broker timestamps, never caller string (blocker B-18) | documented-by-official-docs (MetaQuotes) | `reconciliation_reference` currently checks string only — not authenticated evidence (blocker B-5); day-start denominators caller-supplied (blocker B-6) |

### Sources (integration mechanics)
| # | Source | URL | What it provided |
|---|--------|-----|------------------|
| 1 | MetaQuotes — Python Integration (MQL5 Reference) | https://www.mql5.com/en/docs/python_metatrader5 | `initialize`/`login`/`shutdown`/`version`; Python -> local MT5 terminal -> broker server architecture |
| 2 | ForexTradeLab — Python MT5 Broker Setup Guide (2026) | https://forextradelab.com/blog/python-mt5-broker-setup-guide/ | Terminal-centric model; prerequisites; demo-first; health probe (`initialize`, `terminal_info`, account identity) |
| 3 | UMA Technology — XM API Access: What You Need to Know | https://umatechnology.org/xm-api-access-what-you-need-to-know | XM MT5 page confirms EA support; Python bridge is terminal-attached, not stateless; configuration model separates strategy from env data |
| 4 | UMA Technology — Building a Python Bot for XM Trading | https://umatechnology.org/building-a-python-bot-for-xm-trading | Demo as systems test; reconnect, account-state confirmation, position reconciliation, duplicate-execution avoidance |
| 5 | UMA Technology — XM MT5 Python Package Quickstart | https://umatechnology.org/xm-mt5-python-package-quickstart | Progressive rollout stages; terminal host bootstrap; health probe fails fast on wrong server/login |
| 6 | XM — Trading Platforms (Help Center) | https://www.xm.com/help-center/trading-platforms | Demo accounts exist; MT4/MT5 platforms; server time GMT+2 winter / GMT+3 summer; suffixes by account type |
| 7 | Trading-Strategies.Academy — Does Python Trading Support XM Broker? | https://trading-strategies.academy/archives/850 | XM has no native Python API; MetaTrader5 package is the route; login into terminal authenticates |

---

## 3. Feasibility constraints & blockers carried into the architecture

| ID | Constraint | Source in APEX-1M |
|----|-----------|-------------------|
| C-1 | No native XM Python/REST API; integration is via local MT5 terminal only | XM public docs; MetaQuotes Python docs |
| C-2 | MT5 terminal is Windows-native; no official Linux client; Wine unverified | XM/MetaQuotes docs (no Linux client documented) |
| C-3 | Terminal must be running and logged into the demo account before Python can operate | MetaQuotes Python docs |
| C-4 | SHADOW_SIM must not be bypassed or modified | `app/config.py` (`SHADOW_SIM` default, `LIVE_BLOCKED`); `LIMITATIONS.txt` |
| C-5 | Magic 1001 (baseline/foreign) must not be changed; adapter uses Magic 2002 only | `app/models.py` (`ApexPosition.magic=2002`); `LIMITATIONS.txt` |
| C-6 | No live execution; demo-only; G1 BLOCKED, Phase 2.3 NOT AUTHORIZED | `CAPITAL_PROTECTION.md`; `MASTER_BLOCKER_REGISTER.md`; `LIMITATIONS.txt` |
| C-7 | Broker evidence (date, equity, positions, deals) must not be caller-authenticated at this stage | `MASTER_BLOCKER_REGISTER.md` B-5, B-6, B-18; `LIMITATIONS.txt` |
| C-8 | Symbol metadata (contract size, tick size/value, volume grid, stop level) must be read from demo, never hardcoded | `app/symbol_validator.py` (fail-closed, no defaults); B-23/B-24 |

---

## 4. Open questions requiring XM Demo-account verification

1. Exact demo server name (not derivable from public docs; from welcome email / XM Members Area).
2. Exact tradable symbol strings on the demo server (`GOLD` vs `XAUUSD`; `ETHUSD` vs `ETHUSD#`; suffix depends on account type).
3. Demo account types offered on MT5 (Standard / Ultra Low Standard confirmed to exist; Micro demo not confirmed).
4. Symbol metadata per demo symbol: contract size, min/max lot, volume step, tick size, digits, tick value, stops_level.
5. Typical live spread and swap values (floating; change over time).
6. Dynamic margin tiers and leverage caps for the target entity/account.
7. Wine host feasibility for running the XM MT5 terminal on the APEX host (macOS/Linux).
8. Whether XM MT5 demo allows automated trading / EAs / Python bridge without restriction.

---

## 5. Conclusion

XM MT5 Demo integration is **technically feasible via the MetaTrader5 Python package terminal bridge**, but it is **infrastructure-heavy** (Windows/Wine host + always-on logged-in MT5 terminal) and **not authorized to proceed** under the current gates (G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, SHADOW_SIM only). The correct posture is: preserve all existing SHADOW_SIM functionality, keep the adapter as a future isolated component behind fail-closed risk gating, and treat every broker-specific value as requiring XM Demo verification before any adapter code is written.
