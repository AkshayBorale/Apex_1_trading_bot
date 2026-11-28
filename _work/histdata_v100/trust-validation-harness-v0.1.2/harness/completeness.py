"""Strict point-of-use completeness and identity checks for synthetic records."""
import re
from datetime import datetime
from .evidence import validate_content_hash
from .models import CompletenessEvidence, Outcome, PageEvidence, decide

MARKER="SYNTHETIC_QUERY_COMPLETE_V1"
STREAMS=frozenset({"orders","deals","positions"})
HASH_RE=re.compile(r"^[0-9a-f]{64}$")

def _valid_id(value):
    return isinstance(value,str) and bool(value.strip()) and len(value)<=160

def _valid_timestamp(value):
    return isinstance(value,datetime) and value.tzinfo is not None and value.utcoffset() is not None

def validate_completeness(e, *, expected_account, expected_server, expected_stream):
    """No context defaults: a consumer must name its expected identity and surface."""
    if not isinstance(e,CompletenessEvidence): return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
    reasons=[]
    context=(expected_account,expected_server,expected_stream)
    if not all(_valid_id(x) for x in context): reasons.append(Outcome.REJECT_MISSING_FIELD)
    if not all(_valid_id(getattr(e,k,None)) for k in ("evidence_id","account_id","server_id","stream")):
        reasons.append(Outcome.REJECT_MISSING_FIELD)
    if isinstance(expected_account,str) and isinstance(e.account_id,str) and e.account_id!=expected_account:
        reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if isinstance(expected_server,str) and isinstance(e.server_id,str) and e.server_id!=expected_server:
        reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    if isinstance(expected_stream,str) and isinstance(e.stream,str) and e.stream!=expected_stream:
        reasons.append(Outcome.REJECT_STREAM_MISMATCH)
    if not isinstance(e.stream,str) or e.stream not in STREAMS: reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
    times=[getattr(e,k,None) for k in ("requested_start","requested_end","returned_start","returned_end","snapshot_timestamp")]
    if not all(_valid_timestamp(x) for x in times):
        reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
    if type(e.expected_pages) is not int or e.expected_pages<1:
        reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
    if type(e.final_sequence) is not int or e.final_sequence<1:
        reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
    if not isinstance(e.pages,(tuple,list)):
        reasons.append(Outcome.REJECT_INVALID_COMPLETENESS); pages=[]
    else: pages=list(e.pages)
    if type(e.expected_pages) is int and e.expected_pages>=1 and len(pages)!=e.expected_pages:
        reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
    page_ids=[]; page_sequences=[]; typed_pages=True
    for page in pages:
        if not isinstance(page,PageEvidence):
            reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE); typed_pages=False; continue
        page_id=getattr(page,"page_id",None); seq=getattr(page,"sequence",None)
        if not _valid_id(page_id): reasons.append(Outcome.REJECT_MISSING_FIELD)
        else: page_ids.append(page_id)
        if type(seq) is not int or seq<1:
            reasons.append(Outcome.REJECT_INVALID_SEQUENCE); typed_pages=False
        else: page_sequences.append(seq)
        if not all(_valid_timestamp(getattr(page,k,None)) for k in ("covered_start","covered_end")):
            reasons.append(Outcome.REJECT_INVALID_TIMESTAMP); typed_pages=False
        ph=getattr(page,"payload_hash",None)
        if not isinstance(ph,str) or not HASH_RE.fullmatch(ph): reasons.append(Outcome.REJECT_TAMPERED_EVIDENCE)
    if len(page_ids)!=len(set(page_ids)): reasons.append(Outcome.REJECT_REPLAY)
    if len(page_sequences)!=len(set(page_sequences)): reasons.append(Outcome.REJECT_REPLAY)
    # Sorting is reached only after every sequence has been type/range checked.
    if typed_pages and len(page_sequences)==len(pages):
        ordered=sorted(pages,key=lambda p:p.sequence)
        if [p.sequence for p in ordered]!=list(range(1,len(ordered)+1)):
            reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
        if all(_valid_timestamp(x) for x in times):
            start,end=times[0],times[1]
            if start>=end or times[2]>start or times[3]<end or times[4]<end:
                reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
            for page in ordered:
                if page.covered_start>=page.covered_end: reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
            if ordered:
                if ordered[0].covered_start>start or ordered[-1].covered_end<end:
                    reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
                if e.final_sequence!=ordered[-1].sequence:
                    reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
                for left,right in zip(ordered,ordered[1:]):
                    if left.covered_end<right.covered_start: reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
    if e.completion_marker!=MARKER: reasons.append(Outcome.REJECT_INVALID_COMPLETENESS)
    # Canonical hashing is safe only for structurally supported primitive fields.
    hashable=(all(_valid_id(getattr(e,k,None)) for k in ("evidence_id","account_id","server_id","stream"))
              and all(_valid_timestamp(x) for x in times)
              and type(e.expected_pages) is int and type(e.final_sequence) is int
              and isinstance(e.pages,(tuple,list)) and all(isinstance(p,PageEvidence) for p in e.pages)
              and all(_valid_id(p.page_id) and type(p.sequence) is int and _valid_timestamp(p.covered_start)
                      and _valid_timestamp(p.covered_end) and isinstance(p.payload_hash,str) for p in e.pages)
              and isinstance(e.completion_marker,str))
    if hashable: reasons.extend(validate_content_hash(e).reasons)
    else: reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE)
    return decide(*reasons)
