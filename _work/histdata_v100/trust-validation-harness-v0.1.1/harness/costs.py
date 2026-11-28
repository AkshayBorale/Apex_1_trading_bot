from dataclasses import dataclass
from datetime import timezone
from decimal import Decimal
from .models import PnlComponent, CostInclusion, Outcome, decide

CATEGORIES={"spread","slippage","commission","swap","fees","widening","currency_conversion"}
@dataclass(frozen=True)
class FxConversion:
    base_currency:str; quote_currency:str; rate:Decimal; timestamp:object; evidence_id:str
    def __post_init__(self):
        if not self.rate.is_finite() or self.rate<=0: raise ValueError("FX rate must be finite positive Decimal")

def validate_costs(components,account_currency,now,conversions=(),max_fx_age_seconds=60):
    reasons=[]; ids=[c.component_id for c in components]
    if len(ids)!=len(set(ids)): reasons.append(Outcome.REJECT_COST_MISMATCH)
    attribution=[(c.category,c.source_reference,c.attribution_reference) for c in components]
    if len(attribution)!=len(set(attribution)): reasons.append(Outcome.REJECT_COST_MISMATCH)
    total=Decimal("0")
    for c in components:
        if not isinstance(c,PnlComponent) or c.category not in CATEGORIES or not c.source_reference or not c.attribution_reference:
            reasons.append(Outcome.REJECT_INCOMPLETE); continue
        if c.amount<0: reasons.append(Outcome.REJECT_COST_MISMATCH); continue
        if c.inclusion_status is CostInclusion.ALREADY_IN_EXECUTION_PRICE: continue
        amount=c.amount
        if c.currency!=account_currency:
            candidates=[x for x in conversions if x.evidence_id==c.source_reference and x.timestamp.tzinfo is not None]
            if not candidates: reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY); continue
            fx=candidates[0]
            age=(now.astimezone(timezone.utc)-fx.timestamp.astimezone(timezone.utc)).total_seconds()
            if age<0 or age>max_fx_age_seconds: reasons.append(Outcome.REJECT_STALE); continue
            if fx.base_currency==c.currency and fx.quote_currency==account_currency: amount*=fx.rate
            elif fx.base_currency==account_currency and fx.quote_currency==c.currency: amount/=fx.rate
            else: reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY); continue
        total+=amount
    return decide(*reasons),total
