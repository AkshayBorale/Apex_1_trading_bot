#!/usr/bin/env python3
"""Deterministic Decimal checks for the illustrative Revision 4.3 cost fixtures.

This documentation-only verification does not import or modify the application.
Run from the project root with: python3 tools/documentation_arithmetic_audit.py
"""
from decimal import Decimal, ROUND_CEILING


D = Decimal


def ceil_minor(amount: Decimal, minor: Decimal = D("0.01")) -> Decimal:
    return (amount / minor).to_integral_value(rounding=ROUND_CEILING) * minor


def fixture_xau():
    distance, tick, tick_value, volume = D("3"), D("0.01"), D("1"), D("0.02")
    contract, commission, widening, slip = D("100"), D("0.50"), D("0.02"), D("0.03")
    tick_path = distance / tick * tick_value * volume
    contract_path = distance * contract * volume
    commission_cost = commission * volume
    widening_cost = widening * contract * volume
    slippage_cost = slip * contract * volume
    total = tick_path + commission_cost + widening_cost + slippage_cost
    assert tick_path == contract_path == D("6.00")
    assert total == D("6.11") and ceil_minor(total) == D("6.11")
    return {"tick_path": tick_path, "contract_path": contract_path,
            "commission": commission_cost, "widening": widening_cost,
            "slippage": slippage_cost, "total": total, "ceiling": ceil_minor(total)}


def fixture_btc():
    distance, tick, tick_value, volume = D("200"), D("0.01"), D("0.0001"), D("1")
    contract, commission_rate, entry = D("0.01"), D("0.0002"), D("61240")
    swap_rate_btc, bars = D("0.0003"), D("8")
    tick_path = distance / tick * tick_value * volume
    contract_path = distance * contract * volume
    commission = commission_rate * contract * volume * entry
    swap_btc = swap_rate_btc * contract * volume * bars
    swap_usd = swap_btc * entry
    widening = D("0.10") * contract * volume
    slippage = D("0.20") * contract * volume
    total = tick_path + commission + swap_usd + widening + slippage
    assert tick_path == contract_path == D("2.00")
    assert commission == D("0.12248") and swap_btc == D("0.000024")
    assert swap_usd == D("1.469760") and total == D("3.595240")
    assert ceil_minor(total) == D("3.60")
    return {"tick_path": tick_path, "contract_path": contract_path,
            "commission": commission, "swap_btc": swap_btc, "swap_usd": swap_usd,
            "widening": widening, "slippage": slippage, "total": total,
            "ceiling": ceil_minor(total)}


def fixture_eth():
    distance, tick, tick_value, volume = D("10"), D("0.01"), D("0.01"), D("0.10")
    contract, fx = D("1"), D("1.08")
    tick_path_eur = distance / tick * tick_value * volume
    contract_path_eur = distance * contract * volume
    price_risk_usd = tick_path_eur * fx
    commission, swap, fees = D("0.45"), D("0.36"), D("0.05")
    widening_eur = D("0.34") * contract * volume
    slippage_eur = D("0.45") * contract * volume
    widening_usd, slippage_usd = widening_eur * fx, slippage_eur * fx
    total = price_risk_usd + commission + swap + fees + widening_usd + slippage_usd
    # The historical 0.001 EUR/tick/unit value is dimensionally inconsistent:
    # 0.01 EUR/ETH/tick * 1 ETH/unit = 0.01 EUR/tick/unit.
    historical_tick_path_eur = distance / tick * D("0.001") * volume
    assert tick_path_eur == contract_path_eur == D("1.00")
    assert historical_tick_path_eur == D("0.100")
    assert price_risk_usd == D("1.0800")
    assert widening_usd == D("0.03672") and slippage_usd == D("0.04860")
    assert total == D("2.02532") and ceil_minor(total) == D("2.03")
    return {"corrected_tick_value": tick_value, "tick_path_eur": tick_path_eur,
            "contract_path_eur": contract_path_eur, "historical_wrong_tick_path_eur": historical_tick_path_eur,
            "price_risk_usd": price_risk_usd, "commission": commission, "swap": swap,
            "fees": fees, "widening_eur": widening_eur, "widening_usd": widening_usd,
            "slippage_eur": slippage_eur, "slippage_usd": slippage_usd,
            "total": total, "ceiling": ceil_minor(total)}


def main():
    for name, fn in (("XAUUSD", fixture_xau), ("BTC", fixture_btc), ("ETH", fixture_eth)):
        values = fn()
        print(name)
        for key, value in values.items():
            print("  %s=%s" % (key, value))
    print("PASS: 3 Decimal fixtures; dual price-risk paths agree; conservative cent ceilings verified")


if __name__ == "__main__":
    main()
