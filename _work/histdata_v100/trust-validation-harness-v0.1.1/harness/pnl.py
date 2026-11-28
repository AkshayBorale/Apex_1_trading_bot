from decimal import Decimal
from .costs import validate_costs
from .models import EvidenceClass, Outcome, decide
from .completeness import validate_completeness

def validate_drawdown(snapshot,state,realized,position_capture,now,*,caller_floating_pnl=None,max_age_seconds=60):
    reasons=[]
    if snapshot.account_id!=state.account_id or state.account_id!=position_capture.account_id: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if snapshot.server_id!=state.server_id or state.server_id!=position_capture.server_id: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    if snapshot.evidence_class is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
    if validate_completeness(position_capture.completeness).outcome is not Outcome.ACCEPT_FOR_SYNTHETIC_TEST: reasons.extend(validate_completeness(position_capture.completeness).reasons)
    age=(now-snapshot.timestamp).total_seconds()
    if age<0 or age>max_age_seconds: reasons.append(Outcome.REJECT_STALE)
    if state.day_start_equity<=0 or state.apex_day_start_equity<=0 or snapshot.equity<=0: return decide(*(reasons+[Outcome.REJECT_UNSAFE_RISK])),None,None
    if snapshot.currency=="": reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY)
    all_costs=[]
    for deal in realized:
        if deal.account_id!=state.account_id: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
        if deal.server_id!=state.server_id: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
        if deal.evidence_class is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
        if deal.timestamp>now: reasons.append(Outcome.REJECT_STALE)
        all_costs.extend(deal.costs)
    for pos in position_capture.positions:
        if pos.account_id!=state.account_id: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
        if pos.server_id!=state.server_id: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
        if pos.evidence_class is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
        if pos.timestamp>now: reasons.append(Outcome.REJECT_STALE)
        all_costs.extend(pos.costs)
    cost_decision,_=validate_costs(tuple(all_costs),snapshot.currency,now)
    if not cost_decision.accepted: reasons.extend(cost_decision.reasons)
    def net(gross,costs):
        d,total=validate_costs(costs,snapshot.currency,now)
        return None if not d.accepted else gross-total
    realized_values=[net(d.gross,d.costs) for d in realized if d.magic==2002]
    apex_values=[net(p.gross_floating,p.costs) for p in position_capture.positions if p.magic==2002]
    floating_values=[net(p.gross_floating,p.costs) for p in position_capture.positions]
    if any(x is None for x in (*realized_values,*apex_values,*floating_values)):
        return decide(*(reasons+[Outcome.REJECT_COST_MISMATCH])),None,None
    apx_realized=sum(realized_values,Decimal("0"))
    apx_float=sum(apex_values,Decimal("0"))
    all_float=sum(floating_values,Decimal("0"))
    if all_float!=snapshot.floating_pnl: reasons.append(Outcome.REJECT_CONFLICT)
    if caller_floating_pnl is not None and caller_floating_pnl!=apx_float: reasons.append(Outcome.REJECT_CONFLICT)
    if snapshot.account_id!=state.account_id or snapshot.server_id!=state.server_id: reasons.append(Outcome.REJECT_CONFLICT)
    if snapshot.broker_date!=state.broker_date: reasons.append(Outcome.REJECT_DATE_ROLLOVER)
    account_dd=(state.day_start_equity-snapshot.equity)/state.day_start_equity
    apex_dd=-(apx_realized+apx_float)/state.apex_day_start_equity
    if state.daily_locked or account_dd>=Decimal("0.02") or apex_dd>=Decimal("0.02") or state.executed_trades>=5:
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    decision=decide(*reasons)
    return decision,(apx_realized,apx_float),(account_dd,apex_dd)
