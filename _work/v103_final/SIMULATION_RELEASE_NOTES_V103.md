# APEX-1M Trade Simulation Engine v1.0.3 — Release Notes

**OFFLINE / SHADOW_SIM ONLY.** G1 remains BLOCKED. Phase 2.3 remains NOT
AUTHORIZED. No broker, MT5, XM, network, VPS, SSH, systemd, Wine or order path
was used or added. No live or Demo execution was performed.

## Final remediation (SIM-07-F4)

An independent review found that the v1.0.3 result digest still omitted the
approval provenance fields, so otherwise identical runs authorised by
`OPERATIONAL_FOUNDATION` and `RESEARCH_SYNTHETIC` produced the same digest even
though the report claimed origin was included. `SimulationResult.digest()` now
binds `approval_source`, `approval_intent_id` and `approval_origin` per trade in
its canonical payload. The origin remains a classification label, not
cryptographic proof. Six regression tests cover origin, source and intent
changes, determinism and `summarize()["result_digest"]`.

## Completed implementation

* **SIM-06 — M1 data gaps.** The resolver preserves the latest valid pre-gap
  candle and returns an explicit `DATA_GAP` without a fabricated exit. The
  execution layer no longer uses `exit_bar or entry_bar`. `DataGap` records the
  last valid OHLC/provenance, expected next timestamp, first post-gap timestamp
  (evidence only), missing interval/count, duration, detection time, source and
  classification. `GapClassification` distinguishes internal gaps, trusted
  market closures, incomplete future coverage and unknown intervals. A trusted
  `MarketCalendar` can only be injected explicitly; no calendar is invented.
  Unresolved positions keep the one-position slot, produce no realised P&L or
  equity change, and are excluded from resolved win/loss, expectancy, profit
  factor, drawdown and streak metrics.
* **SIM-07 — explicit approval origin.** `ApprovalOrigin` is exactly
  `OPERATIONAL_FOUNDATION` or `RESEARCH_SYNTHETIC`. Missing, null, empty and
  invalid origins are rejected. `approval_from_decision` no longer defaults to
  operational origin. Origin is preserved through approval, trade, report rows,
  report origin counts and the result digest. `to_dict` / `from_dict` reject a
  missing/null/empty/invalid serialized origin and round-trip a valid one.
* **SIM-04 residual correction.** The observed exit spread is charged as
  observed; it is no longer floored at or replaced by the entry spread.
* **Additional corrections.** `OPEN` trades now report the final feed bar's
  last price/unrealised P&L, not the entry bar. Markdown treats every unresolved
  result (not just `OPEN`) as unresolved. The result digest includes gap
  evidence, last price, unrealised P&L and approval provenance.

## Independently verified

* 139 simulation tests and 773 total tests pass (`pytest`).
* 34 dedicated v1.0.3 SIM-06/SIM-07 tests cover missing candles before TP, SL
  and both; last-valid preservation; multiple valid candles; multiple gaps;
  UTC-midnight gaps; incomplete coverage; trusted closure; unknown closure;
  unresolved reporting; position-slot retention; metric exclusion; no
  fabricated equity; completed-before-gap; duplicate/out-of-order candles;
  missing/null/empty/invalid origins; both valid origins; deterministic
  serialization/digest; replay; and post-gap leakage.
* `compileall`, `tools/trade_simulation_audit.py` (8 modules) and
  `tools/static_audit.py` (81 app modules) pass.
* `tools/strategy_documentation_audit.py` and
  `tools/documentation_arithmetic_audit.py` pass.
* The synthetic report regenerates deterministically.
* All 13 protected Foundation files are byte-identical to the v1.0.2 baseline.
* SIM-01 through SIM-05 and the capital-protection invariants were re-audited
  against source and tests; no protection constant was changed.

## Known limitations

* A trusted market closure is classified but the position remains unresolved;
  closure-aware recovery is a new policy and is not authorized.
* No trading calendar is supplied by default; gaps are classified
  conservatively and a closure is never assumed.
* The exit bar's first observed spread is the intrabar proxy; no tick data is
  invented.
* OHLC intrabar ambiguity remains stop-first; gap-through-open can produce
  worse-than-1R losses.
* MID-only feeds require an explicit spread and are approximate.
* Commission, swap and realised slippage remain unavailable unless supplied;
  the fully adjusted tier is absent without all three.
* No persistence; replay from identical inputs is the restart mechanism.
* Origin is an explicit classification label, not cryptographic proof.

## Deferred work

* Closure-aware resolution/recovery policy (requires explicit authorization).
* Broker-calendar integration (requires trusted metadata and authorization).
* Backtesting Engine development (not started).
* G1 and Phase 2.3 remain blocked/not authorized.

## Not claimed

This release is not a claim of profitability, predictive accuracy, production
readiness, Demo readiness or live-trading readiness.
