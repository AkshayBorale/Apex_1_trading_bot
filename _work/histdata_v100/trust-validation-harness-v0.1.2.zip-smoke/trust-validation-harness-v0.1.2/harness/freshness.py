"""Independent, injected-clock freshness checks for account and risk surfaces."""
from datetime import datetime
import math
from .evidence import valid_sequence, valid_timestamp, validate_content_hash, validate_record_identity
from .models import AccountSnapshot, DealEvidence, EvidenceContext, MarketDataEvidence, Outcome, PositionEvidence, decide

def _surface_key(item):
    return getattr(item,"evidence_id",None) or getattr(item,"position_id",None) or getattr(item,"deal_id",None)

def validate_freshness(evidence,now,*,expected_account,expected_server,max_age_seconds,expected_stream=None):
    if not valid_timestamp(now): return decide(Outcome.REJECT_INVALID_TIMESTAMP)
    if isinstance(max_age_seconds,bool) or not isinstance(max_age_seconds,(int,float)) or not math.isfinite(max_age_seconds) or max_age_seconds<0:
        return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
    items=tuple(evidence) if isinstance(evidence,(tuple,list)) else (evidence,)
    if not items: return decide(Outcome.REJECT_MISSING_FIELD)
    reasons=[]; seen=set()
    allowed=(AccountSnapshot,PositionEvidence,DealEvidence,MarketDataEvidence)
    for item in items:
        if not isinstance(item,allowed): reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        rid=_surface_key(item)
        if not isinstance(rid,str) or not rid.strip(): reasons.append(Outcome.REJECT_MISSING_FIELD)
        elif rid in seen: reasons.append(Outcome.REJECT_REPLAY)
        else: seen.add(rid)
        stream=expected_stream
        if isinstance(item,MarketDataEvidence):
            if not isinstance(item.symbol,str) or not item.symbol.strip(): reasons.append(Outcome.REJECT_MISSING_FIELD)
            stream=item.stream
        identity=validate_record_identity(item,EvidenceContext(expected_account,expected_server,stream or "unspecified"),stream=stream)
        reasons.extend(identity.reasons)
        reasons.extend(validate_content_hash(item).reasons)
        stamp=getattr(item,"timestamp",None)
        if not valid_timestamp(stamp): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP); continue
        seq=getattr(item,"sequence",None)
        if not valid_sequence(seq): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
        age=(now-stamp).total_seconds()
        if age<0 or age>max_age_seconds: reasons.append(Outcome.REJECT_STALE)
    return decide(*reasons)

def validate_market_data_by_symbol(records,now,*,expected_account,expected_server,max_age_by_symbol):
    if not isinstance(records,(tuple,list)) or not records: return decide(Outcome.REJECT_MISSING_FIELD)
    if not isinstance(max_age_by_symbol,dict): return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
    reasons=[]; seen=set()
    for item in records:
        if not isinstance(item,MarketDataEvidence): reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        symbol=item.symbol
        if not isinstance(symbol,str) or symbol not in max_age_by_symbol:
            reasons.append(Outcome.REJECT_MISSING_FIELD); continue
        if symbol in seen: reasons.append(Outcome.REJECT_REPLAY)
        seen.add(symbol)
        reasons.extend(validate_freshness(item,now,expected_account=expected_account,expected_server=expected_server,
                                         max_age_seconds=max_age_by_symbol[symbol],expected_stream=item.stream).reasons)
    missing=set(max_age_by_symbol)-seen
    if missing: reasons.append(Outcome.REJECT_MISSING_FIELD)
    return decide(*reasons)
