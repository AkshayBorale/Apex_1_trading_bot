# Documentation Arithmetic Audit — Revision 4.3

**Method:** Python `Decimal` only; `tools/documentation_arithmetic_audit.py` contains frozen illustrative inputs and assertions. No floating-point arithmetic is used. These are fictional fixtures, not XM metadata, broker costs or evidence. USD is the account currency in the XAU/BTC examples; the ETH example is EUR quote currency converted to USD once. Quoted spread is already inside executable prices; only separate incremental widening is added.

## Canonical formulas and units

Let `D=|entry-stop|` (quote currency per underlying unit), `T` be price units/tick, `V` broker volume units, `C` underlying units/volume unit, and `TV` quote currency/tick/volume unit. Then `N_ticks=D/T`; tick path is `N_ticks × TV × V`; contract path is `D × C × V`. If broker metadata semantics support it, `TV=T×C`. Each path must yield quote currency, agree within a documented instrument tolerance, then convert to account currency exactly once. Commission/swap/fees are direct cash amounts on stated basis. Spread already represented by executable entry/exit prices is not added again. Incremental widening/slippage expressed as quote price per underlying unit is multiplied by contract and volume, then converted once. Totals round upward to the account minor unit.

## Recalculated fixtures

| Asset | Inputs and units | Tick path | Contract path | Other cost calculations | Exact total | Upward cent rounding |
|---|---|---:|---:|---|---:|---:|
| XAUUSD | `D=3 USD/oz`; `T=.01 USD/oz/tick`; `TV=1 USD/tick/lot`; `V=.02 lot`; `C=100 oz/lot`; round-turn commission `.50 USD/lot`; incremental widening `.02 USD/oz`; slip `.03 USD/oz` | `300 ticks × 1 USD/tick/lot × .02 lot = $6.00` | `3 USD/oz × 100 oz/lot × .02 lot = $6.00` | commission `.50 USD/lot×.02 lot=$.01`; widening `.02×100×.02=$.04`; slip `.03×100×.02=$.06`; swap/fees `$0` fixture only | **$6.11** | **$6.11** |
| BTC | `D=200 USD/BTC`; `T=.01 USD/BTC/tick`; `TV=.0001 USD/tick/unit`; `V=1 unit`; `C=.01 BTC/unit`; entry `$61,240/BTC`; round-turn commission `.02%` of notional; swap `.0003 BTC/BTC-position/bar`, 8 bars; widening `.10 USD/BTC`; slip `.20 USD/BTC` | `20,000 ticks×.0001 USD/tick/unit×1 unit=$2.00` | `200 USD/BTC×.01 BTC/unit×1 unit=$2.00` | commission `.0002×.01 BTC×61,240 USD/BTC=$.12248`; swap `.0003×.01 BTC×8=.000024 BTC`, then `×61,240 USD/BTC=$1.46976`; widen `$0.001`; slip `$0.002`; fees `$0` fixture | **$3.59524** | **$3.60** |
| ETH | `D=10 EUR/ETH`; `T=.01 EUR/ETH/tick`; corrected `TV=.01 EUR/tick/unit`; `V=.10 unit`; `C=1 ETH/unit`; `FX=1.08 USD/EUR`; commission `$0.45`, swap `$0.36`, fees `$0.05` direct USD fixture; widening `.34 EUR/ETH`; slip `.45 EUR/ETH` | `1,000 ticks×.01 EUR/tick/unit×.10 unit=€1.00`; converted `×1.08=$1.08` | `10 EUR/ETH×1 ETH/unit×.10 unit=€1.00`; converted `×1.08=$1.08` | commission $.45 + swap $.36 + fees $.05; widen `.34 EUR/ETH×1 ETH/unit×.10 unit=.034 EUR×1.08=$.03672`; slip `.45×1×.10=.045 EUR×1.08=$.04860`; observed spread embedded and added $0 | **$2.02532** | **$2.03** |

## ETH correction derivation

The old `TV=.001 EUR/tick/unit` contradicted the other fixture metadata. `T=.01 EUR/ETH/tick × C=1 ETH/unit = .01 EUR/tick/unit`. The old tick calculation was `1,000×.001×.10=€0.10`, while the contract calculation was `10 EUR/ETH×1 ETH/unit×.10 unit=€1.00`. This is a 10× mismatch.

With corrected `TV=.01`, both methods give €1.00. Convert price risk once: `€1.00×1.08 USD/EUR=$1.08`. Other stated USD cash costs sum to `$0.86`. Incremental widening and slip convert to `$0.03672+$0.04860`. Thus `$1.08+$0.86+$0.03672+$0.04860=$2.02532`, conservatively rounded upward to **$2.03**. The old `$1.05332/$1.06` is withdrawn.

## Verification

Command: `python3 tools/documentation_arithmetic_audit.py`  
Result: **PASS** — three deterministic Decimal fixtures; dual price-risk paths match; historical ETH mismatch reproduced; components, exact totals and upward-cent rounding asserted. Full stdout is included in the Revision 4.3 package. This verifies arithmetic internal to the stated examples only. It does not verify real broker contracts, quote currency, executable spread, commission basis, swap rules, FX quote side, fees or slippage.
