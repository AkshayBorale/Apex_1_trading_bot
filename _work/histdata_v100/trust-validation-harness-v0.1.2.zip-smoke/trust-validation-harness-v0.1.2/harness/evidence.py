"""Shared structural and content-identity validation."""
import re
from datetime import datetime
from decimal import Decimal
from .integrity import digest
from .models import DealCapture, DealEvidence, EvidenceContext, Outcome, PositionCapture, PositionEvidence, decide

HASH_RE=re.compile(r"^[0-9a-f]{64}$")

def valid_timestamp(value):
    return isinstance(value,datetime) and value.tzinfo is not None and value.utcoffset() is not None

def valid_sequence(value):
    return type(value) is int and value>0

def valid_decimal(value):
    return isinstance(value,Decimal) and value.is_finite()

def validate_expected_context(context):
    if not isinstance(context,EvidenceContext): return decide(Outcome.REJECT_MISSING_FIELD)
    if not all(isinstance(x,str) and x.strip() for x in (context.account_id,context.server_id,context.stream)):
        return decide(Outcome.REJECT_MISSING_FIELD)
    return decide()

def validate_record_identity(record,context,*,stream=None):
    ctx=validate_expected_context(context)
    if not ctx.accepted: return ctx
    if not all(isinstance(getattr(record,k,None),str) and getattr(record,k).strip() for k in ("account_id","server_id")):
        return decide(Outcome.REJECT_MISSING_FIELD)
    if record.account_id!=context.account_id: return decide(Outcome.REJECT_ACCOUNT_MISMATCH)
    if record.server_id!=context.server_id: return decide(Outcome.REJECT_SERVER_MISMATCH)
    if stream is not None and stream!=context.stream: return decide(Outcome.REJECT_STREAM_MISMATCH)
    return decide()

def validate_content_hash(record):
    value=getattr(record,"payload_hash",None)
    if not isinstance(value,str) or not HASH_RE.fullmatch(value):
        return decide(Outcome.REJECT_TAMPERED_EVIDENCE)
    try: expected=digest(record)
    except (TypeError,ValueError,OverflowError): return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
    if value!=expected: return decide(Outcome.REJECT_TAMPERED_EVIDENCE)
    return decide()

def validate_position_capture(capture,*,expected_account,expected_server):
    from .completeness import validate_completeness
    if not isinstance(capture,PositionCapture): return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
    reasons=list(validate_record_identity(capture,EvidenceContext(expected_account,expected_server,"positions"),stream="positions").reasons)
    reasons.extend(validate_completeness(capture.completeness,expected_account=expected_account,expected_server=expected_server,expected_stream="positions").reasons)
    if not valid_sequence(capture.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
    if not valid_timestamp(capture.captured_at): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
    if not isinstance(capture.positions,(tuple,list)): return decide(*(reasons+[Outcome.REJECT_MALFORMED_EVIDENCE]))
    reasons.extend(validate_content_hash(capture).reasons)
    for item in capture.positions:
        if not isinstance(item,PositionEvidence): reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        reasons.extend(validate_record_identity(item,EvidenceContext(expected_account,expected_server,"positions"),stream="positions").reasons)
        if not valid_sequence(item.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
        if not valid_timestamp(item.timestamp): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
        reasons.extend(validate_content_hash(item).reasons)
    return decide(*reasons)

def validate_deal_capture(capture,*,expected_account,expected_server):
    from .completeness import validate_completeness
    if not isinstance(capture,DealCapture): return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
    reasons=list(validate_record_identity(capture,EvidenceContext(expected_account,expected_server,"deals"),stream="deals").reasons)
    reasons.extend(validate_completeness(capture.completeness,expected_account=expected_account,expected_server=expected_server,expected_stream="deals").reasons)
    if not valid_sequence(capture.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
    if not valid_timestamp(capture.captured_at): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
    if not isinstance(capture.deals,(tuple,list)): return decide(*(reasons+[Outcome.REJECT_MALFORMED_EVIDENCE]))
    reasons.extend(validate_content_hash(capture).reasons)
    for item in capture.deals:
        if not isinstance(item,DealEvidence): reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); continue
        reasons.extend(validate_record_identity(item,EvidenceContext(expected_account,expected_server,"deals"),stream="deals").reasons)
        if not valid_sequence(item.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
        if not valid_timestamp(item.timestamp): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
        reasons.extend(validate_content_hash(item).reasons)
    return decide(*reasons)
