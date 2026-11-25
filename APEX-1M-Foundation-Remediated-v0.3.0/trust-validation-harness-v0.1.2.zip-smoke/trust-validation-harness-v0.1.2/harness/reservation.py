"""Reservation reconciliation validates evidence then atomically consumes its identity."""
from datetime import datetime
from decimal import Decimal
from .completeness import STREAMS, validate_completeness
from .evidence import valid_sequence, valid_timestamp, validate_content_hash
from .models import EvidenceClass, Outcome, ReconciliationCapture, Reservation, decide

def reconcile(reservation,capture,store,*,expected_account,expected_server,expected_state_version,reference=None):
    reasons=[]
    if not isinstance(reservation,Reservation) or not isinstance(capture,ReconciliationCapture):
        return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
    if store is None or not hasattr(store,"consume"):
        return decide(Outcome.REJECT_AUDIT_FAILURE)
    if not all(isinstance(x,str) and x.strip() for x in (expected_account,expected_server)):
        return decide(Outcome.REJECT_MISSING_FIELD)
    if reservation.account_id!=expected_account: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if reservation.server_id!=expected_server: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    if capture.account_id!=expected_account: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if capture.server_id!=expected_server: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    if not all(isinstance(x,str) and x.strip() for x in (reservation.intent_id,reservation.reservation_id,reservation.symbol)):
        reasons.append(Outcome.REJECT_MISSING_FIELD)
    if not valid_sequence(capture.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
    if not valid_timestamp(capture.captured_at) or not valid_timestamp(reservation.created_at):
        reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
    elif capture.captured_at<reservation.created_at: reasons.append(Outcome.REJECT_STALE)
    if not isinstance(capture.capture_id,str) or not capture.capture_id.strip(): reasons.append(Outcome.REJECT_MISSING_FIELD)
    reasons.extend(validate_content_hash(capture).reasons)
    if any(not isinstance(getattr(capture,name,None),(tuple,list)) for name in ("orders","deals","positions")):
        return decide(*(reasons+[Outcome.REJECT_MALFORMED_EVIDENCE]))
    if not isinstance(capture.completeness,(tuple,list)):
        reasons.append(Outcome.REJECT_INVALID_COMPLETENESS); checks={}
    else:
        checks={}
        for comp in capture.completeness:
            if not isinstance(getattr(comp,"stream",None),str) or comp.stream in checks:
                reasons.append(Outcome.REJECT_INVALID_COMPLETENESS); continue
            checks[comp.stream]=comp
    if set(checks)!=set(STREAMS): reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
    else:
        for stream in sorted(STREAMS):
            comp=checks[stream]
            d=validate_completeness(comp,expected_account=expected_account,expected_server=expected_server,expected_stream=stream)
            reasons.extend(d.reasons)
            if valid_timestamp(capture.captured_at) and valid_timestamp(comp.requested_start) and valid_timestamp(comp.requested_end):
                if comp.requested_start>reservation.created_at or comp.requested_end<capture.captured_at:
                    reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
    collections=(("orders",capture.orders,"order_id"),("deals",capture.deals,"deal_id"),("positions",capture.positions,"position_id"))
    for stream,records,id_field in collections:
        seen=set()
        for item in records:
            if not all(isinstance(getattr(item,k,None),str) and getattr(item,k).strip() for k in ("account_id","server_id",id_field)):
                reasons.append(Outcome.REJECT_MISSING_FIELD); continue
            if item.account_id!=expected_account: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
            if item.server_id!=expected_server: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
            if getattr(item,"evidence_class",None) is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
            if not valid_sequence(getattr(item,"sequence",None)): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
            stamp=getattr(item,"timestamp",None)
            if not valid_timestamp(stamp) or not valid_timestamp(capture.captured_at): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
            elif stamp<reservation.created_at or stamp>capture.captured_at: reasons.append(Outcome.REJECT_STALE)
            reasons.extend(validate_content_hash(item).reasons)
            record_id=getattr(item,id_field)
            if record_id in seen: reasons.append(Outcome.REJECT_REPLAY)
            seen.add(record_id)
    matched_orders=[o for o in capture.orders if getattr(o,"intent_id",None)==reservation.intent_id or getattr(o,"reservation_id",None)==reservation.reservation_id]
    matched_deals=[d for d in capture.deals if getattr(d,"intent_id",None)==reservation.intent_id or getattr(d,"reservation_id",None)==reservation.reservation_id]
    matched_positions=[p for p in capture.positions if getattr(p,"reservation_id",None)==reservation.reservation_id or getattr(p,"intent_id",None)==reservation.intent_id]
    for record in (*matched_orders,*matched_deals):
        if (getattr(record,"symbol",None),getattr(record,"direction",None),getattr(record,"volume",None))!=(reservation.symbol,reservation.direction,reservation.volume):
            reasons.append(Outcome.REJECT_CONFLICT)
    if matched_orders or matched_deals or matched_positions: reasons.append(Outcome.REJECT_CONFLICT)
    if reservation.status not in {"SUBMITTED","OPEN","AMBIGUOUS"}: reasons.append(Outcome.REJECT_CONFLICT)
    if reference is not None and reference!=capture.payload_hash: reasons.append(Outcome.REJECT_CONFLICT)
    if reasons: return decide(*reasons)
    return store.consume(reservation,capture,expected_state_version=expected_state_version)
