from decimal import Decimal
from .decision_engine import decide
from .models import Outcome

D = Decimal


def validate_risk(*, equity, proposed_risk, account_day_start, account_current, apex_day_start,
                  apex_realized, apex_floating, commission, swap, positions, trades_today,
                  loss_streak, now_minute, cooldown_until_minute, spread, stop_distance,
                  stop_loss_present=True, take_profit_present=True, minimum_lot_risk=None,
                  martingale=False, grid=False, averaging_down=False, ml_risk=None,
                  account_present=True, fresh=True, caller_day_start=None, day_lock=False,
                  floating_loss_verified=True, loss_streak_verified=True, commission_count=1, swap_count=1):
    reasons = []
    vals = (equity, proposed_risk, account_day_start, account_current, apex_day_start,
            apex_realized, apex_floating, commission, swap, spread, stop_distance)
    if not account_present or not fresh or any(not isinstance(v, Decimal) or not v.is_finite() for v in vals):
        return decide((Outcome.REJECT_INCOMPLETE,))
    if not floating_loss_verified or not loss_streak_verified:
        reasons.append(Outcome.REJECT_UNTRUSTED)
    if commission_count != 1 or swap_count != 1:
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if equity <= 0 or proposed_risk < 0 or proposed_risk > equity * D("0.005"):
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if account_day_start <= 0 or (account_day_start-account_current)/account_day_start >= D("0.02"):
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    apex_net = apex_realized + apex_floating + commission + swap
    if apex_day_start <= 0 or -apex_net/apex_day_start >= D("0.02"):
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if caller_day_start is not None and caller_day_start != account_day_start:
        reasons.append(Outcome.REJECT_UNTRUSTED)
    if day_lock or len(positions) > 1 or trades_today >= 5:
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if loss_streak >= 3 and now_minute < cooldown_until_minute:
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if stop_distance <= 0 or spread / stop_distance > D("0.20"):
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if minimum_lot_risk is not None and minimum_lot_risk > equity*D("0.005"):
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if not stop_loss_present or not take_profit_present or martingale or grid or averaging_down:
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if ml_risk is not None and ml_risk > proposed_risk:
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    return decide(reasons)
