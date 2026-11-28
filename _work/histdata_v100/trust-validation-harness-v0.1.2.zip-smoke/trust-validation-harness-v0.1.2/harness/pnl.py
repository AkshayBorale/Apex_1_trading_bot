from decimal import Decimal
import math
from .completeness import validate_completeness
from .costs import validate_costs
from .evidence import valid_decimal, valid_sequence, valid_timestamp, validate_content_hash
from .freshness import validate_freshness
from .models import AccountSnapshot, DailyRiskState, DealCapture, DealEvidence, EvidenceClass, FreshnessPolicy, Outcome, PositionCapture, PositionEvidence, decide

def validate_drawdown(snapshot,state,deal_capture,position_capture,now,*,caller_floating_pnl=None,
                      freshness_policy=None,max_snapshot_span_seconds=60):
    policy=freshness_policy or FreshnessPolicy()
    if isinstance(max_snapshot_span_seconds,bool) or not isinstance(max_snapshot_span_seconds,(int,float)) or not math.isfinite(max_snapshot_span_seconds) or max_snapshot_span_seconds<0:
        return decide(Outcome.REJECT_MALFORMED_EVIDENCE),None,None
    if not isinstance(snapshot,AccountSnapshot) or not isinstance(state,DailyRiskState):
        return decide(Outcome.REJECT_MALFORMED_EVIDENCE),None,None
    if not isinstance(deal_capture,DealCapture) or not isinstance(position_capture,PositionCapture):
        return decide(Outcome.REJECT_MALFORMED_EVIDENCE),None,None
    expected_account,expected_server=state.account_id,state.server_id
    reasons=[]
    for record in (snapshot,deal_capture,position_capture):
        if record.account_id!=expected_account: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
        if record.server_id!=expected_server: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    if snapshot.evidence_class is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
    if not valid_sequence(snapshot.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
    if not valid_timestamp(snapshot.timestamp): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
    if not validate_content_hash(snapshot).accepted: reasons.append(Outcome.REJECT_TAMPERED_EVIDENCE)
    account_fresh=validate_freshness(snapshot,now,expected_account=expected_account,expected_server=expected_server,
                                     max_age_seconds=policy.account_max_age_seconds,expected_stream="account")
    reasons.extend(account_fresh.reasons)
    pc=validate_completeness(position_capture.completeness,expected_account=expected_account,expected_server=expected_server,expected_stream="positions")
    dc=validate_completeness(deal_capture.completeness,expected_account=expected_account,expected_server=expected_server,expected_stream="deals")
    reasons.extend(pc.reasons); reasons.extend(dc.reasons)
    for capture,stream in ((position_capture,"positions"),(deal_capture,"deals")):
        if not valid_sequence(capture.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
        if not valid_timestamp(capture.captured_at): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
        if not isinstance(capture.evidence_id,str) or not capture.evidence_id.strip(): reasons.append(Outcome.REJECT_MISSING_FIELD)
        reasons.extend(validate_content_hash(capture).reasons)
        if valid_timestamp(capture.captured_at) and valid_timestamp(now):
            age=(now-capture.captured_at).total_seconds()
            limit=policy.positions_max_age_seconds if stream=="positions" else policy.deals_max_age_seconds
            if age<0 or age>limit: reasons.append(Outcome.REJECT_STALE)
    if not isinstance(position_capture.positions,(tuple,list)) or not isinstance(deal_capture.deals,(tuple,list)):
        return decide(*(reasons+[Outcome.REJECT_MALFORMED_EVIDENCE])),None,None
    for item in (*position_capture.positions,*deal_capture.deals):
        if not isinstance(item,(PositionEvidence,DealEvidence)):
            reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        if not isinstance(item.costs,(tuple,list)):
            reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        gross=item.gross_floating if isinstance(item,PositionEvidence) else item.gross
        if not valid_decimal(gross): reasons.append(Outcome.REJECT_INVALID_DECIMAL)
    pos_fresh=validate_freshness(position_capture.positions,now,expected_account=expected_account,expected_server=expected_server,
                                 max_age_seconds=policy.positions_max_age_seconds,expected_stream="positions") if position_capture.positions else decide()
    deal_fresh=validate_freshness(deal_capture.deals,now,expected_account=expected_account,expected_server=expected_server,
                                  max_age_seconds=policy.deals_max_age_seconds,expected_stream="deals") if deal_capture.deals else decide()
    reasons.extend(pos_fresh.reasons); reasons.extend(deal_fresh.reasons)
    for item in (*position_capture.positions,*deal_capture.deals):
        if not isinstance(item,(PositionEvidence,DealEvidence)) or not isinstance(item.costs,(tuple,list)): continue
        if item.evidence_class is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
        if not valid_sequence(item.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
        if not validate_content_hash(item).accepted: reasons.append(Outcome.REJECT_TAMPERED_EVIDENCE)
    stamps=[snapshot.timestamp,position_capture.captured_at,deal_capture.captured_at]
    if all(valid_timestamp(x) for x in stamps):
        seconds=[x.timestamp() for x in stamps]
        if max(seconds)-min(seconds)>max_snapshot_span_seconds: reasons.append(Outcome.REJECT_STALE)
    if not isinstance(snapshot.currency,str) or not snapshot.currency.strip(): reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY)
    for value in (snapshot.balance,snapshot.equity,snapshot.floating_pnl,state.day_start_equity,state.apex_day_start_equity):
        if not valid_decimal(value): reasons.append(Outcome.REJECT_INVALID_DECIMAL)
    if reasons: return decide(*reasons),None,None
    if state.day_start_equity<=0 or state.apex_day_start_equity<=0 or snapshot.equity<=0:
        return decide(Outcome.REJECT_UNSAFE_RISK),None,None
    costs=[]
    for item in (*position_capture.positions,*deal_capture.deals): costs.extend(item.costs)
    cost_result,_=validate_costs(tuple(costs),snapshot.currency,now)
    if not cost_result.accepted: return decide(*cost_result.reasons),None,None
    def net(gross,parts):
        checked,amount=validate_costs(tuple(parts),snapshot.currency,now)
        return None if not checked.accepted else gross-amount
    realized_values=[net(d.gross,d.costs) for d in deal_capture.deals if d.magic==2002]
    apex_values=[net(p.gross_floating,p.costs) for p in position_capture.positions if p.magic==2002]
    all_values=[net(p.gross_floating,p.costs) for p in position_capture.positions]
    if any(v is None for v in (*realized_values,*apex_values,*all_values)):
        return decide(Outcome.REJECT_COST_MISMATCH),None,None
    if any(not valid_decimal(v) for v in (*realized_values,*apex_values,*all_values)):
        return decide(Outcome.REJECT_INVALID_DECIMAL),None,None
    realized=sum(realized_values,Decimal("0")); apex_float=sum(apex_values,Decimal("0")); all_float=sum(all_values,Decimal("0"))
    if all_float!=snapshot.floating_pnl: reasons.append(Outcome.REJECT_CONFLICT)
    if caller_floating_pnl is not None and caller_floating_pnl!=apex_float: reasons.append(Outcome.REJECT_CONFLICT)
    if snapshot.broker_date!=state.broker_date: reasons.append(Outcome.REJECT_DATE_ROLLOVER)
    account_dd=(state.day_start_equity-snapshot.equity)/state.day_start_equity
    apex_dd=-(realized+apex_float)/state.apex_day_start_equity
    if state.daily_locked or account_dd>=Decimal("0.02") or apex_dd>=Decimal("0.02") or state.executed_trades>=5:
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    return decide(*reasons),(realized,apex_float),(account_dd,apex_dd)
