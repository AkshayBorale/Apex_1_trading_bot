from decimal import Decimal, ROUND_CEILING
from .decision_engine import decide
from .models import Outcome


def validate_symbol_cost(*, tick_size, tick_value, contract_size, volume_min, volume_step,
                         profit_currency, account_currency, tolerance, metadata_fresh=True,
                         fx_supported=True, conversion_valid=True, commission=Decimal("0"),
                         swap=Decimal("0"), extra_costs=(), rounding=ROUND_CEILING):
    vals = (tick_size, tick_value, contract_size, volume_min, volume_step, tolerance, commission, swap)
    if any(not isinstance(v, Decimal) or not v.is_finite() for v in vals):
        return decide((Outcome.REJECT_INCOMPLETE,))
    reasons = []
    if not metadata_fresh:
        reasons.append(Outcome.REJECT_STALE)
    if any(v <= 0 for v in (tick_size, tick_value, contract_size, volume_min, volume_step)):
        reasons.append(Outcome.REJECT_COST_MISMATCH)
    if profit_currency != account_currency:
        reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY)
    if not fx_supported or not conversion_valid:
        reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY)
    expected = tick_size * contract_size
    if abs(tick_value-expected) > tolerance:
        reasons.append(Outcome.REJECT_COST_MISMATCH)
    if any(not isinstance(x, Decimal) or not x.is_finite() or x < 0 for x in extra_costs):
        reasons.append(Outcome.REJECT_COST_MISMATCH)
    if len(set(extra_costs)) != len(tuple(extra_costs)):
        reasons.append(Outcome.REJECT_COST_MISMATCH)
    return decide(reasons)


def round_cost_up(amount, quantum):
    if not amount.is_finite() or not quantum.is_finite() or quantum <= 0 or amount < 0:
        return decide((Outcome.REJECT_COST_MISMATCH,))
    return (amount / quantum).to_integral_value(rounding=ROUND_CEILING) * quantum
