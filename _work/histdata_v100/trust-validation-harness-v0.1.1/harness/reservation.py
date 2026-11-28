from .completeness import validate_completeness
from .models import decide, Outcome, EvidenceClass
from .integrity import digest

REQUIRED_STREAMS={"orders","deals","positions"}

def reconcile(reservation,capture,state,*,reference=None):
    reasons=[]
    if not reservation or not capture: return decide(Outcome.REJECT_INCOMPLETE)
    if not state: return decide(Outcome.REJECT_AUDIT_FAILURE)
    if (state.account_id,state.server_id)!=(reservation.account_id,reservation.server_id): reasons.append(Outcome.REJECT_AUDIT_FAILURE)
    if capture.payload_hash!=digest(capture): reasons.append(Outcome.REJECT_AUDIT_FAILURE)
    if capture.account_id!=reservation.account_id: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if capture.server_id!=reservation.server_id: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    if capture.captured_at<reservation.created_at: reasons.append(Outcome.REJECT_STALE)
    if capture.sequence<=state.highwater or capture.payload_hash in set(state.used_capture_hashes): reasons.append(Outcome.REJECT_REPLAY)
    streams={e.stream:e for e in capture.completeness}
    if set(streams)!=REQUIRED_STREAMS: reasons.append(Outcome.REJECT_INCOMPLETE)
    else:
        for stream in sorted(REQUIRED_STREAMS):
            e=streams[stream]
            if e.account_id!=reservation.account_id: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
            if e.server_id!=reservation.server_id: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
            if validate_completeness(e).outcome is not Outcome.ACCEPT_FOR_SYNTHETIC_TEST: reasons.extend(validate_completeness(e).reasons)
            if e.requested_start>reservation.created_at or e.requested_end<capture.captured_at: reasons.append(Outcome.REJECT_INCOMPLETE)
    if reference is not None and reference!=capture.payload_hash: reasons.append(Outcome.REJECT_CONFLICT)
    for item in (*capture.orders,*capture.deals,*capture.positions):
        if item.account_id!=reservation.account_id: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
        if item.server_id!=reservation.server_id: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
        if getattr(item,"evidence_class",EvidenceClass.B_LOCAL) is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
        if item.timestamp<reservation.created_at or item.timestamp>capture.captured_at: reasons.append(Outcome.REJECT_STALE)
    matched_orders=[o for o in capture.orders if o.intent_id==reservation.intent_id or o.reservation_id==reservation.reservation_id]
    matched_deals=[d for d in capture.deals if d.intent_id==reservation.intent_id or d.reservation_id==reservation.reservation_id]
    matched_positions=[p for p in capture.positions if p.reservation_id==reservation.reservation_id or p.intent_id==reservation.intent_id]
    for record in (*matched_orders,*matched_deals):
        if record.symbol!=reservation.symbol or record.direction!=reservation.direction or record.volume!=reservation.volume: reasons.append(Outcome.REJECT_CONFLICT)
    if matched_orders or matched_deals or matched_positions: reasons.append(Outcome.REJECT_CONFLICT)
    if reservation.status not in {"SUBMITTED","OPEN","AMBIGUOUS"}: reasons.append(Outcome.REJECT_CONFLICT)
    return decide(*reasons)
