# Trade Simulation Engine v1.0.3 — Limitations

1. **Offline only.** No broker, MT5, XM, WebRequest, VPS, SSH, systemd or order
   path exists. No live or Demo execution was performed or can be performed by
   this module.
2. **No real market history.** The supplied synthetic report uses deterministic
   generated prices and synthetic symbol metadata. It does not describe real
   XAUUSD/BTCUSD/ETHUSD behaviour and is not profitability evidence.
3. **No commission, swap or realised-slippage feed.** Those costs remain
   `UNAVAILABLE`; the fully cost-adjusted tier is deliberately absent. Entry and
   exit spreads are modeled independently from BID/ASK data, or from an explicit
   MID-only observation.
4. **MID-only approximation.** Without BID/ASK, execution uses mid prices,
   every trade is flagged `approximate`, and a separate spread charge is
   applied. Midpoint is never presented as an executable bid/ask quote.
5. **OHLC ambiguity.** Intrabar tick order is unknowable. Stop and target in
   one bar is scored as a stop. An open gap through stop/target resolves at the
   executable open and can produce worse-than-1R losses. The exit bar's first
   observed spread is the intrabar proxy; no tick data is invented.
6. **M1 data gaps are unresolved.** A missing M1 interval produces an explicit
   `DATA_GAP` with structured evidence. The engine preserves the latest valid
   pre-gap candle and does not fabricate an exit, stop, target, realised P&L or
   equity change. The position remains unresolved and retains the one-position
   slot. It is excluded from resolved win/loss, expectancy, profit factor,
   drawdown and streak metrics.
7. **Gap classification is conservative.** Without injected trusted calendar
   metadata, a gap is `INTERNAL_DATA_GAP` or `UNKNOWN_INTERVAL`; a market
   closure is never assumed. A trusted `KNOWN_MARKET_CLOSURE` is classified but
   the position still remains unresolved because no recovery policy is
   authorized. `INCOMPLETE_FUTURE_COVERAGE` is distinguished from an internal
   gap when the dataset ends before the outcome horizon.
8. **No closure-aware recovery.** Resuming resolution after a trusted closure
   would be a new resolution policy. It is deferred pending explicit
   authorization and is not implemented.
9. **Entry policy.** Entry is the executable open of the first completed M1 bar
   at/after evaluation, not a limit or stop order. Unfilled-limit behaviour is
   not modeled.
10. **UTC calendar day.** Offline there is no broker calendar; the five-trade
    cap and the 2.0% daily drawdown lock use UTC dates, with the day opening at
    00:00 UTC and cross-midnight positions counted in the day they close. This is
    not a venue session and is not broker-date support.
11. **Risk approval boundary.** The simulator does not approve trades, never
    calls `evaluate_risk_proposal` and never opens the Foundation database. It
    requires an externally issued `RiskApproval` whose signal id, decision intent
    and equity snapshot all match. `FoundationRiskGate` is disabled with
    `OperationalRiskGateForbidden`; research approvals are labelled
    `RESEARCH_SYNTHETIC`. `ApprovalOrigin` is an explicit classification label,
    not cryptographic proof of who created the approval. See
    `SIMULATION_RISK_APPROVAL_INTEGRATION.md`.
12. **No persistence.** Restart means a fresh engine over identical inputs.
    Simulation records are not written to SQLite, and the protected Foundation
    schema is unchanged.
13. **Not accepted, profitable, production-ready, Demo-ready or live-ready.**
    G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED.
