from dataclasses import dataclass
from decimal import Decimal
from .evidence import valid_decimal, valid_timestamp
from .models import CostInclusion, Outcome, PnlComponent, decide

CATEGORIES={"spread","slippage","commission","swap","fees","widening","currency_conversion"}
@dataclass(frozen=True)
class FxConversion:
    base_currency:str; quote_currency:str; rate:Decimal; timestamp:object; evidence_id:str
    account_id:str="SYNTH_ACCOUNT_001"; server_id:str="SYNTH_SERVER_001"; stream:str="fx"

def validate_costs(components,account_currency,now,conversions=(),max_fx_age_seconds=60):
    if not isinstance(components,(tuple,list)) or not isinstance(conversions,(tuple,list)):
        return decide(Outcome.REJECT_MALFORMED_EVIDENCE),Decimal("0")
    if not isinstance(account_currency,str) or not account_currency.strip():
        return decide(Outcome.REJECT_MISSING_FIELD),Decimal("0")
    if not valid_timestamp(now): return decide(Outcome.REJECT_INVALID_TIMESTAMP),Decimal("0")
    reasons=[]; total=Decimal("0"); ids=[]; attributions=[]
    for c in components:
        if not isinstance(c,PnlComponent): reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        identity=(c.component_id,c.category,c.currency,c.source_reference,c.attribution_reference)
        if not all(isinstance(x,str) and x.strip() for x in identity): reasons.append(Outcome.REJECT_MISSING_FIELD); continue
        ids.append(c.component_id); attributions.append((c.category,c.source_reference,c.attribution_reference))
        if c.category not in CATEGORIES: reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE)
        if not valid_decimal(c.amount): reasons.append(Outcome.REJECT_INVALID_DECIMAL); continue
        if c.amount<0: reasons.append(Outcome.REJECT_COST_MISMATCH); continue
        if not isinstance(c.inclusion_status,CostInclusion): reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        if c.inclusion_status is CostInclusion.ALREADY_IN_EXECUTION_PRICE: continue
        amount=c.amount
        if c.currency!=account_currency:
            matches=[]
            for fx in conversions:
                if not isinstance(fx,FxConversion): continue
                if fx.evidence_id!=c.source_reference: continue
                if not valid_decimal(fx.rate) or fx.rate<=0 or not valid_timestamp(fx.timestamp): continue
                matches.append(fx)
            if not matches: reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY); continue
            fx=matches[0]; age=(now-fx.timestamp).total_seconds()
            if age<0 or age>max_fx_age_seconds: reasons.append(Outcome.REJECT_STALE); continue
            if fx.base_currency==c.currency and fx.quote_currency==account_currency: amount*=fx.rate
            elif fx.base_currency==account_currency and fx.quote_currency==c.currency: amount/=fx.rate
            else: reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY); continue
        total+=amount
    if len(ids)!=len(set(ids)) or len(attributions)!=len(set(attributions)):
        reasons.append(Outcome.REJECT_COST_MISMATCH)
    return decide(*reasons),total
