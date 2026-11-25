"""Fail-closed validation of explicit broker-supplied symbol metadata."""
from dataclasses import dataclass
import math
import numbers
from typing import Optional


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    symbol: str
    reason: Optional[str] = None
    contract_size: float = 0.0
    tick_size: float = 0.0
    tick_value: float = 0.0
    point: float = 0.0
    volume_min: float = 0.0
    volume_max: float = 0.0
    volume_step: float = 0.0
    stops_level: int = -1
    trade_mode_full: bool = False
    profit_currency: str = ""
    base_currency: str = ""


SUPPORTED_BASE_CURRENCIES = frozenset(("XAU", "BTC", "ETH"))


def validate_symbol_properties(symbol: str, broker_properties: Optional[dict] = None,
                               account_currency: Optional[str] = None,
                               expected_base_currency: Optional[str] = None) -> ValidationResult:
    """Validate broker metadata only. No defaults, symbol inference, or contract assumptions."""
    if not isinstance(symbol, str) or not symbol.strip():
        return ValidationResult(False, "", "Non-empty broker symbol required")
    if not isinstance(broker_properties, dict):
        return ValidationResult(False, symbol, "Broker-supplied symbol properties required; fail closed")
    if not isinstance(account_currency, str) or not account_currency.strip():
        return ValidationResult(False, symbol, "Explicit account_currency required")
    if expected_base_currency is not None and (
        not isinstance(expected_base_currency, str) or not expected_base_currency.strip()
    ):
        return ValidationResult(False, symbol, "expected_base_currency must be a non-empty string")
    required = ("symbol", "base_currency", "contract_size", "tick_size", "tick_value", "point",
                "volume_min", "volume_step", "volume_max", "stops_level", "trade_mode", "currency_profit")
    missing = [k for k in required if k not in broker_properties or broker_properties[k] is None]
    if missing:
        return ValidationResult(False, symbol, "Missing broker properties: " + ", ".join(missing))
    b = broker_properties
    if not isinstance(b["symbol"], str) or not b["symbol"].strip() or b["symbol"] != symbol:
        return ValidationResult(False, symbol, "explicit broker symbol identity mismatch")
    numeric_fields = ("contract_size", "tick_size", "tick_value", "point", "volume_min",
                      "volume_step", "volume_max", "stops_level")
    if any(isinstance(b[name], bool) or not isinstance(b[name], numbers.Real)
           for name in numeric_fields):
        return ValidationResult(False, symbol, "Broker numeric properties must be real numbers, not bool or strings")
    try:
        if not isinstance(b["base_currency"], str) or not isinstance(b["currency_profit"], str):
            return ValidationResult(False, symbol, "Broker currencies must be strings")
        base = b["base_currency"].strip().upper()
        profit = b["currency_profit"].strip().upper()
        nums = {k: float(b[k]) for k in numeric_fields}
    except (TypeError, ValueError, OverflowError):
        return ValidationResult(False, symbol, "Invalid numeric broker symbol property")
    if not base or not profit or not all(math.isfinite(v) for v in nums.values()):
        return ValidationResult(False, symbol, "Broker properties must be finite and currencies non-empty")
    if base not in SUPPORTED_BASE_CURRENCIES:
        return ValidationResult(False, symbol, "unsupported broker base currency")
    if expected_base_currency is not None and base != expected_base_currency.strip().upper():
        return ValidationResult(False, symbol, "broker base currency does not match requested asset")
    positive = ("contract_size", "tick_size", "tick_value", "point", "volume_min", "volume_step", "volume_max")
    if any(nums[k] <= 0 for k in positive):
        return ValidationResult(False, symbol, "Contract, tick, point, and volume properties must be positive")
    if nums["stops_level"] < 0 or not nums["stops_level"].is_integer():
        return ValidationResult(False, symbol, "stops_level must be a non-negative integer")
    if nums["volume_max"] < nums["volume_min"] or nums["volume_step"] > nums["volume_max"]:
        return ValidationResult(False, symbol, "Invalid volume bounds or step")
    steps = (nums["volume_max"] - nums["volume_min"]) / nums["volume_step"]
    if abs(steps - round(steps)) > 1e-7:
        return ValidationResult(False, symbol, "volume bounds are inconsistent with volume_step")
    mode = b["trade_mode"]
    is_full = (mode.strip().upper() == "FULL") if isinstance(mode, str) else (mode == 4 and not isinstance(mode, bool))
    if not is_full:
        return ValidationResult(False, symbol, "trade_mode must be FULL")
    if profit != account_currency.strip().upper():
        return ValidationResult(False, symbol, "currency_profit must equal account_currency")
    return ValidationResult(True, symbol, None, nums["contract_size"], nums["tick_size"], nums["tick_value"],
                            nums["point"], nums["volume_min"], nums["volume_max"], nums["volume_step"],
                            int(nums["stops_level"]), True, profit, base)


def check_min_lot_overflow(*args, **kwargs):
    raise NotImplementedError("Standalone sizing is disabled; use evaluate_risk_proposal")


def check_spread_guard(*args, **kwargs):
    raise NotImplementedError("Standalone approval gates are disabled; use evaluate_risk_proposal")


__all__ = ["ValidationResult", "validate_symbol_properties"]
