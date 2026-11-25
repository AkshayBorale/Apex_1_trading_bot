from datetime import timezone
import re
from .models import CompletenessEvidence, decide, Outcome

MARKER="SYNTHETIC_QUERY_COMPLETE_V1"

def validate_completeness(e):
    if not isinstance(e,CompletenessEvidence): return decide(Outcome.REJECT_INCOMPLETE)
    reasons=[]
    if not all((e.evidence_id,e.account_id,e.server_id,e.stream)): reasons.append(Outcome.REJECT_INCOMPLETE)
    if not all(x.tzinfo is not None and x.utcoffset() is not None for x in (e.requested_start,e.requested_end,e.returned_start,e.returned_end,e.snapshot_timestamp)):
        return decide(Outcome.REJECT_INCOMPLETE)
    if e.requested_start>=e.requested_end or e.returned_start>e.requested_start or e.returned_end<e.requested_end or e.snapshot_timestamp<e.requested_end:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    if not isinstance(e.expected_pages,int) or isinstance(e.expected_pages,bool) or e.expected_pages<1 or len(e.pages)!=e.expected_pages: reasons.append(Outcome.REJECT_INCOMPLETE)
    ids=[p.page_id for p in e.pages]; seq=[p.sequence for p in e.pages]
    if len(ids)!=len(set(ids)) or len(seq)!=len(set(seq)): reasons.append(Outcome.REJECT_REPLAY)
    ordered=sorted(e.pages,key=lambda p:p.sequence)
    if [p.sequence for p in ordered]!=list(range(1,e.expected_pages+1)): reasons.append(Outcome.REJECT_SEQUENCE_GAP)
    for p in ordered:
        if (not p.page_id or not isinstance(p.sequence,int) or isinstance(p.sequence,bool)
            or not isinstance(p.payload_hash,str) or not re.fullmatch(r"[0-9a-f]{64}",p.payload_hash)
            or any(x.tzinfo is None or x.utcoffset() is None for x in (p.covered_start,p.covered_end))
            or p.covered_start>=p.covered_end):
            reasons.append(Outcome.REJECT_INCOMPLETE)
    if ordered:
        if e.final_sequence!=ordered[-1].sequence or e.completion_marker!=MARKER: reasons.append(Outcome.REJECT_INCOMPLETE)
        if ordered[0].covered_start>e.requested_start or ordered[-1].covered_end<e.requested_end: reasons.append(Outcome.REJECT_INCOMPLETE)
        for left,right in zip(ordered,ordered[1:]):
            if left.covered_end<right.covered_start: reasons.append(Outcome.REJECT_INCOMPLETE)
    return decide(*reasons)
