# Trade Simulation Engine v1.0.2 — Limitations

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
   one bar is scored as a stop. Gaps resolve at the executable open and can
   produce worse-than-1R losses. The spread at an intrabar exit touch is also
   unobservable: the exit bar's first spread is used, floored at the entry
   spread, and no tick data is invented.
6. **Entry policy.** Entry is the executable open of the first completed M1 bar
   at/after evaluation, not a limit or stop order. Unfilled-limit behaviour is
   not modeled.
7. **UTC calendar day.** Offline there is no broker calendar; the five-trade
   cap and the 2.0% daily drawdown lock use UTC dates, with the day opening at
   00:00 UTC and cross-midnight positions counted in the day they close. This is
   not a venue session and is not broker-date support.
8. **Risk approval boundary.** The simulator does not approve trades, never
   calls `evaluate_risk_proposal` and never opens the Foundation database. It
   requires an externally issued `RiskApproval` whose signal id, decision intent
   and equity snapshot all match. `FoundationRiskGate` is disabled with
   `OperationalRiskGateForbidden`; research approvals are labelled
   `RESEARCH_SYNTHETIC`. See `SIMULATION_RISK_APPROVAL_INTEGRATION.md`.
9. **No persistence.** Restart means a fresh engine over identical inputs.
   Simulation records are not written to SQLite, and the protected Foundation
   schema is unchanged.
10. **Not accepted, profitable, production-ready, Demo-ready or live-ready.**
    G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED.
