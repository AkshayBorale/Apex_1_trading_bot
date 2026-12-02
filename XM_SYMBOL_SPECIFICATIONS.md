# XM Symbol Specifications — XAUUSD, BTCUSD, ETHUSD (MT5) (Revision 2)

**Project:** APEX-1M trading bot. Source: XM broker instrument specifications research (web research only).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `db1565e`).
**Method:** Web research only — no XM connection, no credentials, no demo/live account accessed. Every value is labeled `VERIFIED — XM documentation/site`, `Requires XM Demo-account verification`, `DERIVED`, or `Third-party live read`.
**Execution mode:** SHADOW_SIM only. Symbol metadata below is **research input for a future Demo adapter**; nothing here is implemented, hardcoded, or consumed by runtime code.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only.
**Metadata-model correction (Revision 2):** Section 5 documents the gap between `SymbolMetadata` (`app/market_data/models.py`) and the fields `validate_symbol_properties()` (`app/symbol_validator.py`) requires, and states the resolution decision. No broker-specific value may be hardcoded (blockers B-23/B-24).

---

## Verification label legend

| Label | Meaning |
|-------|---------|
| `VERIFIED — XM documentation/site` | Taken from an XM publication (xm.com instrument/trading-conditions pages, XM Help Center, or XM's official localized site xem.fxsignup.com) |
| `Requires XM Demo-account verification` | Not confirmed by any XM publication read for this report; must be read from an XM Demo MT5 `SymbolInfo` before the adapter depends on it |
| `DERIVED` | Computed from verified XM values (e.g., tick value = tick size × contract size); still verify on demo |
| `Third-party live read` | Read from a live XMGlobal-MT5 server by metatrader-vps.com (not an XM publication); treat as requires-demo-verification |

**XM claim labeling policy:** official XM evidence (xm.com / xem.fxsignup.com / XM Help Center), secondary evidence (third-party sites such as metatrader-vps.com, FXRecap, ReadyTrades, Investingoal, CB-Dogs), and Demo-only verification (values that can only be confirmed against a live XM Demo MT5 account) are labeled separately per row and summarized in §6. Demo-only values never become implementation inputs.

---

## 1. XAUUSD (Gold) on XM MT5

**Symbol note:** XM's MT5 symbol for spot gold is `GOLD`, **not** `XAUUSD`. XM's official instrument list gives `GOLD` (Standard), `GOLDmicro` (Micro), `GOLD#` (Ultra Low Standard), `GOLDm#` (Ultra Low Micro). Third-party live server reads also report `GOLD`. Some third-party sites write `XAUUSD`. The APEX-1M canonical symbol `XAUUSD` must be mapped to whatever string resolves on the target demo server — do not hardcode.

| Field | Value | Verification status |
|-------|-------|---------------------|
| Broker symbol (MT5) | `GOLD` (Standard / Ultra Low Standard); `GOLDmicro` (Micro); `GOLD#` (Ultra Low Standard); `GOLDm#` (Ultra Low Micro). Third-party sources also write `XAUUSD`. | `Requires XM Demo-account verification` for the exact string on the target demo account. `VERIFIED — XM documentation/site` that XM uses `GOLD` with account-type suffixes (XM official instrument list; XM Help Center suffix rules). |
| Contract size (units per lot) | 100 troy oz (Standard / Ultra Low Standard); 1 troy oz (Micro / Ultra Low Micro) | `VERIFIED — XM documentation/site` (XM official instrument list: GOLD 100 oz standard, 1 oz micro) |
| Minimum lot (volume_min) | 0.01 lot (Standard); 0.1 lot (Micro, per XM Japan; cb-dogs notes Micro min 0.1 lot on MT5) | `Requires XM Demo-account verification` (conflicting secondary notes on Micro/MT5; Standard 0.01 is XM-documented) |
| Maximum lot | 50 lots per ticket | `VERIFIED — XM documentation/site` (XM official instrument list) |
| Volume step | Not stated by XM; 0.01 reported by metatrader-vps live read | `Requires XM Demo-account verification` |
| Tick size | Not stated by XM; 0.01 reported by metatrader-vps live read (consistent with 2 digits) | `Requires XM Demo-account verification` |
| Tick value | ~$1.00 per lot if tick size 0.01 × contract 100 | `DERIVED` — `Requires XM Demo-account verification` |
| Digits / price precision | Not stated by XM; 2 reported by metatrader-vps live read | `Requires XM Demo-account verification` |
| Trading hours (server time) | Mon–Thu 01:05–23:55; Fri 01:05–23:50 (GMT+2 winter / GMT+3 summer); Friday closes 5 min early | `VERIFIED — XM documentation/site` (XM official trading-hours page) |
| Daily break | Approx. 1 hour each weekday in early morning; exact server-time window not confirmed from XM docs read | `Requires XM Demo-account verification` |
| Typical spread | XM does not publish fixed metals spreads. Indicative: Standard avg ~5.5 pts / min ~4.0 (third-party); XMTrading Japan lists min spread 4 for Standard; measured 0.56 pts on a live read (metatrader-vps). Ultra Low quoted as low as ~2.4 (third-party). | `Requires XM Demo-account verification` (spread is floating; "as low as" figures are indicative only) |
| Stop level (min SL/TP/pending distance) | Not published in XM docs read for this report | `Requires XM Demo-account verification` (critical: the validator rejects SL/TP closer than STOPS_LEVEL) |
| Margin requirement / leverage | Gold max 1:1000 (Standard). Margin = Lots × Contract Size × Market Price ÷ Leverage, in USD (XM Help Center). Effective leverage steps down with equity (e.g., 500:1 above ~$40,000 equity per third-party; XM "stable leverage" policy) | Partially `VERIFIED — XM documentation/site` (max leverage + margin formula); tier boundaries `Requires XM Demo-account verification` |
| Long vs short differ | Swap differs (long −94.64 vs short +12.17 pts per metatrader-vps live read). XM official notes swap arises on GOLD positions carried over but does not publish values. | `Requires XM Demo-account verification` (values); directionally `VERIFIED — XM documentation/site` that swap applies to both carry directions |

**XM account-type caveat (official):** contract size, minimum volume, and symbol suffix all differ by account type (100 oz vs 1 oz lot; 0.01 vs 0.1 lot min; `GOLD` vs `GOLDmicro`/`GOLD#`/`GOLDm#`). XM's site says specs may vary by account type/entity.

---

## 2. BTCUSD (Bitcoin vs US Dollar) on XM MT5

| Field | Value | Verification status |
|-------|-------|---------------------|
| Broker symbol (MT5) | `BTCUSD` | `VERIFIED — XM documentation/site` (xm.com instrument page: Symbols BTCUSD). Account-type suffix rules (Ultra Low Standard `#`) may apply — `Requires XM Demo-account verification` for the exact tradable string on the target account. |
| Contract size | 1 Token (1 BTC) | `VERIFIED — XM documentation/site` (xm.com: "Value of 1 lot: 1 Token") |
| Minimum lot (volume_min) | 0.01 | `VERIFIED — XM documentation/site` (xm.com: Min/Max Trade Size 0.01/80; XM official: all crypto CFDs tradable from 0.01 lot) |
| Maximum lot | 80 | `VERIFIED — XM documentation/site` (xm.com) |
| Volume step | Not stated by XM; 0.01 per metatrader-vps live read | `Requires XM Demo-account verification` |
| Tick size | 0.01000 | `VERIFIED — XM documentation/site` (xm.com: "Min. Price Fluctuation 0.01000") |
| Tick value | 0.01 USD | `VERIFIED — XM documentation/site` (xm.com: "Value of Minimum Price Fluctuation 0.01 USD") |
| Digits / price precision | Not stated by XM; 2 per metatrader-vps live read | `Requires XM Demo-account verification` |
| Trading hours (server time) | 24 hours/day, 7 days/week, including weekends; suspended Sat 10:05–10:35 GMT+2 for server maintenance | `VERIFIED — XM documentation/site` (XM official trading-hours page: crypto CFDs 24/7; Sat maintenance window) |
| Daily break | Only the Saturday maintenance window (10:05–10:35 GMT+2) | `VERIFIED — XM documentation/site` |
| Typical spread | "As low as" 92.80 (quote currency, i.e. ~$92.80) per xm.com; third-party cites avg ~40 | `VERIFIED — XM documentation/site` for the "as low as" figure (indicative, variable); `Requires XM Demo-account verification` for live-typical spread |
| Stop level (min SL/TP/pending distance) | 0 (Limit and Stop Levels = 0) | `VERIFIED — XM documentation/site` (xm.com trading-conditions table) |
| Margin requirement / leverage | Min margin percentage 0.2%. Dynamic margin (lot-tiered): 0–40 lots 0.20% (1:500); 40–120 0.40% (1:250); 120–200 2% (1:50); 200+ lots 100% (1:1). Formula: lots × contract size × open price × margin ratio | `VERIFIED — XM documentation/site` (xm.com: 0.2% min margin; XM official dynamic-margin table for BTCUSD). Tier boundaries vary by entity — verify on the target demo account. |
| Long vs short differ | No — swap identical on both sides (−2,654.84 pts long and short per xm.com) | `VERIFIED — XM documentation/site` (values as published; verify current values on demo) |

---

## 3. ETHUSD (Ethereum vs US Dollar) on XM MT5

| Field | Value | Verification status |
|-------|-------|---------------------|
| Broker symbol (MT5) | `ETHUSD`; `ETHUSD#` on Ultra Low Standard (xm.com instrument page shows `ETHUSD#`) | `VERIFIED — XM documentation/site` that both strings exist; `Requires XM Demo-account verification` for which string is tradable on the target account (suffix depends on account type per XM Help Center). |
| Contract size | 1 Token (1 ETH) | `VERIFIED — XM documentation/site` (xm.com: "Value of 1 lot: 1 Token") |
| Minimum lot (volume_min) | 0.02 on Ultra Low (xm.com: ETHUSD# Min/Max 0.02/1180); XM official instrument list and XM Japan state ETHUSD 0.01/1180 ("all Cryptocurrency CFDs from 0.01 lot") | `Requires XM Demo-account verification` — conflicting figures across XM entity pages (0.01 vs 0.02); confirm on the target demo account |
| Maximum lot | 1,180 | `VERIFIED — XM documentation/site` (xm.com and XM official instrument list agree: 1180) |
| Volume step | Not stated by XM; 0.01 per metatrader-vps live read | `Requires XM Demo-account verification` |
| Tick size | 0.01000 | `VERIFIED — XM documentation/site` (xm.com ETHUSD# page: "Min. Price Fluctuation 0.01000") |
| Tick value | 0.01 USD | `VERIFIED — XM documentation/site` (xm.com: "Value of Minimum Price Fluctuation 0.01 USD") |
| Digits / price precision | Not stated by XM; 2 per metatrader-vps live read | `Requires XM Demo-account verification` |
| Trading hours (server time) | 24 hours/day, 7 days/week, including weekends; suspended Sat 10:05–10:35 GMT+2 for server maintenance | `VERIFIED — XM documentation/site` (XM official trading-hours page) |
| Daily break | Only the Saturday maintenance window (10:05–10:35 GMT+2) | `VERIFIED — XM documentation/site` |
| Typical spread | "As low as" 5.10 per xm.com (ETHUSD# page); third-party cites avg ~3 | `VERIFIED — XM documentation/site` for the "as low as" figure (indicative, variable); `Requires XM Demo-account verification` for live-typical spread |
| Stop level (min SL/TP/pending distance) | 0 (Limit and Stop Levels = 0) | `VERIFIED — XM documentation/site` (xm.com trading-conditions table) |
| Margin requirement / leverage | Min margin percentage 0.2%. Dynamic margin (xm.com ETHUSD# page): 0–285 lots 0.2% (500:1); 285–850 0.4% (250:1); 850–1400 2% (50:1); 1400+ lots 100% (1:1). XM Japan's dynamic table shows different tier boundaries (0–590 / 590–1770 / 1770–2950 / 2950+ lots) — entity difference | `VERIFIED — XM documentation/site` for min margin 0.2% and tier concept; tier boundaries `Requires XM Demo-account verification` on the target account/entity |
| Long vs short differ | No — swap identical on both sides (−146.34 pts long and short per xm.com ETHUSD# page) | `VERIFIED — XM documentation/site` (values as published; verify current values on demo) |

---

## 4. General XM facts (all three instruments)

| Fact | Value | Verification status |
|------|-------|---------------------|
| Account types offered | Standard, Micro, Ultra Low Standard, Ultra Low Micro, Shares (XM Help Center names these five real account types). XM's public site lists Standard, Ultra Low, Shares; Zero/raw-spread mentioned by some third parties and XMTrading Japan — conflicting; availability varies by entity | `Requires XM Demo-account verification` for which types exist on the target entity; `VERIFIED — XM documentation/site` for the five named real types |
| MT5 demo accounts offered | Yes — XM Help Center confirms demo accounts exist with full platform features; third-party: demo available on MT4 and MT5, Standard and Ultra Low Standard types only (no Micro demo), up to 5 active demos, closed after 60 days inactivity, virtual balance settable by client | Demo existence `VERIFIED — XM documentation/site`; demo types/platform availability `Requires XM Demo-account verification` |
| MT5 demo server name pattern | Third-party: `XMGlobal-MT5` (+ numbered `XMGlobal-MT5 2`, `4`–`22`; no `3`), `XM.COM-MT5` (EU entity), `XMMena-MT5`; demo naming variously `XMGlobal-Demo` (mostly MT4 context) — sources conflict and none is an XM publication | `Requires XM Demo-account verification` — exact server string comes from the XM welcome email / Members Area, not public docs |
| Server time (MT4/MT5) | GMT+2 during winter, GMT+3 during summer; cannot be changed in terminal | `VERIFIED — XM documentation/site` (XM Help Center: Trading Platforms) |
| Symbol suffixes by account type (MT4/MT5) | Standard: no suffix (e.g. EURUSD); Micro: `micro`; Ultra Low Standard: `#`; Ultra Low Micro: `m#` | `VERIFIED — XM documentation/site` (XM Help Center). Applies to gold/crypto too — confirm exact strings per instrument on demo |
| Margin call / stop-out levels | Third-party: margin call at 50% margin level, stop-out at 20% (same on all account types) | `Requires XM Demo-account verification` (not confirmed in XM docs read for this report) |
| Conditions vary by account type / entity | XM states instrument names, trading conditions, leverage caps, and trading hours differ by account type and XM entity; current values must be checked on the platform after login | `VERIFIED — XM documentation/site` (XM Help Center + official instrument/trading-hours pages) |

---

## 5. Metadata model compatibility (Revision 2, correction 4)

**Original issue:** The runtime symbol validator (`app/symbol_validator.py`, `validate_symbol_properties()`) requires broker-supplied properties with keys `symbol`, `base_currency`, `contract_size`, `tick_size`, `tick_value`, `point`, `volume_min`, `volume_step`, `volume_max`, `stops_level`, `trade_mode`, `currency_profit`, plus `account_currency` and `expected_base_currency`. The market-data contract `SymbolMetadata` (`app/market_data/models.py`) exposes `broker_symbol`, `canonical_symbol`, `base_currency`, `quote_currency`, `profit_currency`, `contract_size`, `tick_size`, `tick_value`, `digits`, `volume_min`, `volume_max`, `volume_step`, `calculation_mode`, `trading_status`, `source`, `effective_timestamp`, `account_currency`, `version`.

| Validator-required field | Present in SymbolMetadata? | Notes |
|--------------------------|---------------------------|-------|
| symbol | Yes (`broker_symbol`) | key name differs; validator also requires `broker_properties["symbol"] == symbol` |
| base_currency | Yes | |
| contract_size | Yes (`Optional[Decimal]`) | validator requires finite positive |
| tick_size | Yes | |
| tick_value | Yes (`Optional[Decimal]`) | |
| **point** | **No** | `digits` is present; `point = 10^-digits` is derivable but the validator requires an explicit broker `point` |
| volume_min | Yes | |
| volume_step | Yes | |
| volume_max | Yes | |
| **stops_level** | **No** | required; must be a non-negative integer |
| **trade_mode** | **No** | validator requires `FULL` (`SYMBOL_TRADE_MODE_FULL`) |
| **currency_profit** | **No** | `profit_currency` exists with same semantics; validator key name is `currency_profit` |

**Proposed resolution:** Do not hardcode broker defaults (B-23/B-24). Either (a) extend `SymbolMetadata` with `point`, `stops_level`, `trade_mode`, and `currency_profit`, or (b) introduce a separate validated broker specification model (recommended: `BrokerSymbolSpec` / XM symbol spec in the future `app/xm_mt5/` package) populated from the XM Demo MT5 `symbol_info()` and validated through `validate_symbol_properties()` before any sizing or order-building consumes it. `SymbolMetadata` remains the market-data contract; the broker spec remains the fail-closed validation input. Decision between (a) and (b) is a design review item, not an implementation item. No code change is made in this revision.

**Sources for this section:** `app/symbol_validator.py` (validator source inspected); `app/market_data/models.py` (`SymbolMetadata` source inspected); `app/models.py` (`SymbolSpec`, `InstrumentSnapshot` inspected).

---

## 6. Values that MUST be confirmed against a live XM Demo account before adapter implementation

1. **Exact broker symbol strings** on the target demo MT5 server — `GOLD` vs `XAUUSD` for gold; `BTCUSD`; `ETHUSD` vs `ETHUSD#` (suffix depends on account type: none / `micro` / `#` / `m#`). The runtime symbol validator must read properties, never hardcode suffixes (APEX-1M rule; B-23/B-24).
2. **Contract size per account type** — gold 100 oz vs 1 oz (Standard vs Micro) changes every lot-size and margin calculation.
3. **Minimum lot and volume step** — ETHUSD min lot conflicts across sources (0.01 vs 0.02); volume step not published by XM for any of the three symbols.
4. **Tick size, digits, tick value** — not published by XM for gold; digits/tick size not published for BTCUSD/ETHUSD. Tick value is derived (tick size × contract size) and must be re-checked.
5. **Stop level (STOPS_LEVEL)** — not published by XM for gold; required by the validator before attaching SL/TP/pending orders. Published as 0 for BTCUSD/ETHUSD on xm.com but must be confirmed live.
6. **Trading hours incl. daily break & maintenance windows** — session open/close confirmed from XM docs; the ~1-hour weekday break and exact server-time maintenance windows are not confirmed from XM publications.
7. **Live typical spread** — XM publishes only "as low as" indicative figures; spreads are floating and widen off-hours/news.
8. **Swap long vs short** — differs for gold (long pays, short earns per live read); identical for crypto as published. Values change over time.
9. **Dynamic margin tiers & leverage caps for the target entity/account** — tier boundaries differ between XM global and XM Japan pages; max leverage steps down with equity.
10. **Demo server name** — cannot be derived from docs; read from the welcome email / XM Members Area (e.g., an `XMGlobal-MT5 N` variant or `XM.COM-MT5`).

**Bottom line for implementation:** Only the following can be treated as XM-documented constants for the adapter mapping: symbol family (`GOLD`/`BTCUSD`/`ETHUSD` with account suffixes), gold contract size (100 oz standard / 1 oz micro), BTCUSD/ETHUSD contract size (1 token), BTCUSD min/max lot (0.01/80), ETHUSD max lot (1,180), BTCUSD/ETHUSD min price fluctuation (0.01000) and tick value (0.01 USD), stop level 0 for BTCUSD/ETHUSD, crypto trading hours (24/7 minus Sat 10:05–10:35 GMT+2 maintenance), gold session hours (Mon–Thu 01:05–23:55, Fri 01:05–23:50 GMT+2), GMT+2/3 server time, margin formulas, and the suffix rules. Everything else (min lot for gold Micro/ETHUSD, volume steps, tick size/digits, gold stop level, spreads, swap values, exact demo server, demo account types) requires XM Demo verification.

---

## 7. Source list

| # | Source | URL | Evidence label | What it provided |
|---|--------|-----|----------------|------------------|
| 1 | XM — Trade BTCUSD | https://xm.com/cryptocurrencies/bitcoin | official-XM-docs | BTCUSD: symbol, 0.2% min margin, spread-as-low-as 92.80, min price fluctuation 0.01000, tick value 0.01 USD, 1 lot = 1 token, min/max 0.01/80, swaps −2654.84 both sides, stop level 0 |
| 2 | XM — Trade ETHUSD# Ultra Low | https://xm.com/cryptocurrencies/ethereumultralow | official-XM-docs | ETHUSD#: 0.2% min margin, spread 5.10, min price fluctuation 0.01000, tick value 0.01 USD, 1 lot = 1 token, min/max 0.02/1180, swaps −146.34 both sides, stop level 0, dynamic margin tiers |
| 3 | XM Help Center — instrument suffixes by account type | https://www.xm.com/help-center/trading-walkthroughs/faq-how-do-i-find-the-instruments-related-to-my-account-type-on-my-trading-terminal | official-XM-docs | Standard no suffix / Micro `micro` / Ultra Low Standard `#` / Ultra Low Micro `m#` |
| 4 | XM Help Center — Trading Platforms | https://www.xm.com/help-center/trading-platforms | official-XM-docs | Server time GMT+2 winter / GMT+3 summer; MT5 instrument classes; micro accounts need `micro` instruments |
| 5 | XM Help Center — What is margin | https://xm.com/help-center/trading_accounts/faq-what-is-margin | official-XM-docs | Margin formulas: gold/silver = lots × contract size × price ÷ leverage; CFDs = lots × contract size × price × margin % |
| 6 | XM (official localized site) — Instruments | https://xem.fxsignup.com/en/reason/instruments.html | official-XM-docs | GOLD 100 oz standard / 1 oz micro, min/max 0.01/50, leverage 1:1000; ETHUSD 1 ETH, 0.01/1180, dynamic margin 0.2%; crypto CFD list; suffixes per account type |
| 7 | XM (official localized site) — GOLD trading | https://xem.fxsignup.com/en/reason/gold.html | official-XM-docs | GOLD symbols per account type: GOLD / GOLDmicro / GOLD# / GOLDm#; min trade 0.01 lot standard; max leverage 1:1000 |
| 8 | XM (official localized site) — Trading hours | https://xem.fxsignup.com/en/reason/tradingtime.html | official-XM-docs | GOLD/Silver: Mon–Thu 01:05–23:55, Fri 01:05–23:50 GMT+2 (GMT+3 summer), Fri closes 5 min early; crypto 24/7 incl. weekends; Sat maintenance 10:05–10:35 GMT+2 |
| 9 | XM (official localized site) — Cryptocurrency CFDs | https://xem.fxsignup.com/en/reason/crypto-cfds.html | official-XM-docs | BTCUSD dynamic margin tiers 0–40 lots 0.20% (1:500) etc.; crypto CFDs 24/7, dynamic margin, 1:500 max on BTCUSD/ETHUSD |
| 10 | metatrader-vps.com — XM gold (third-party live read) | https://metatrader-vps.com/broker-data/answers/xm/gold | third-party live read | Symbol `GOLD` on live XMGlobal-MT5; contract 100; digits 2; min lot 0.01; step 0.01; max 50; swaps −94.64/+12.17; tick value 1 |
| 11 | metatrader-vps.com — XM BTCUSD (third-party live read) | https://metatrader-vps.com/broker-data/answers/xm/btcusd | third-party live read | Symbol `BTCUSD`; contract 1; digits 2; min lot 0.01; step 0.01; max 80; swaps −3212.18 both sides |
| 12 | metatrader-vps.com — XM ETHUSD (third-party live read) | https://metatrader-vps.com/broker-data/answers/xm/ethusd | third-party live read | Symbol `ETHUSD`; contract 1; digits 2; min lot 0.02; step 0.01; max 1,180; swaps −100.79 both sides |
| 13 | FXRecap — XM gold trading (secondary) | https://fxrecap.com/top-broker/xm-review/trade-gold | secondary | Standard gold avg spread 5.5 / min 4.0, up to 1:1000; Ultra Low as low as ~2.4; GOLD24-7 separate MT5 instrument |
| 14 | FXRecap — XM crypto trading (secondary) | https://fxrecap.com/top-broker/xm-review/crypto-trading | secondary | BTCUSD avg spread ~40, ETHUSD avg ~3, up to 1:1000; 24/7 crypto trading |
| 15 | CB-Dogs — XM gold spread & conditions (secondary, cites XMTrading Japan official Oct 2026) | https://cb-dogs.com/en/learn/xm-gold-spread-trading-conditions | secondary | Per-account gold table: contract size 100 oz / 1 oz micro; min/max 0.01/50; symbol names GOLD/GOLDmicro/GOLD./GOLD#; min spreads 4/4/1/2; leverage 1000:1 / 500:1 Zero |
| 16 | ReadyTrades — XM MT5 server names (third-party) | https://www.ready-trade.com/blog/xm-mt5-server-names | third-party | `XMGlobal-MT5` / `XMGlobal-MT5 2` / `4`–`22` / `XM.COM-MT5` / `XMMena-MT5`; demo on same server family |
| 17 | Investingoal — XM demo account (secondary) | https://investingoal.com/broker/xm/demo-account/ | secondary | Demo types Standard + Ultra Low Standard; no Micro demo; up to 5 demos; 60-day inactivity close; MT4 and MT5 |