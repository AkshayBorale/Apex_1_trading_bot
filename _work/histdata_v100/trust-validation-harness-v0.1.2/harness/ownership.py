from dataclasses import dataclass
from .completeness import validate_completeness
from .evidence import valid_sequence, valid_timestamp, validate_content_hash
from .evidence import validate_content_hash
from .models import EvidenceClass, Outcome, PositionCapture, PositionEvidence, decide

@dataclass(frozen=True)
class OwnershipResult:
    decision:object; apex_positions:tuple; foreign_target:tuple; foreign_other_symbols:tuple
    @property
    def may_open(self): return self.decision.accepted and not self.apex_positions

def classify_positions(margin_mode,target_symbol,capture,expected_account,expected_server):
    if not isinstance(capture,PositionCapture): return OwnershipResult(decide(Outcome.REJECT_MALFORMED_EVIDENCE),(),(),())
    reasons=[]
    if not isinstance(capture.account_id,str) or capture.account_id!=expected_account: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if not isinstance(capture.server_id,str) or capture.server_id!=expected_server: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    d=validate_completeness(capture.completeness,expected_account=expected_account,expected_server=expected_server,expected_stream="positions")
    reasons.extend(d.reasons)
    if not valid_sequence(capture.sequence): reasons.append(Outcome.REJECT_INVALID_SEQUENCE)
    if not valid_timestamp(capture.captured_at): reasons.append(Outcome.REJECT_INVALID_TIMESTAMP)
    if not isinstance(capture.evidence_id,str) or not capture.evidence_id.strip(): reasons.append(Outcome.REJECT_MISSING_FIELD)
    reasons.extend(validate_content_hash(capture).reasons)
    if not isinstance(capture.positions,(tuple,list)): reasons.append(Outcome.REJECT_MALFORMED_EVIDENCE)
    if reasons: return OwnershipResult(decide(*reasons),(),(),())
    mode=str(margin_mode).upper()
    if mode not in {"HEDGING","RETAIL_HEDGING","NETTING","RETAIL_NETTING"}:
        return OwnershipResult(decide(Outcome.REJECT_UNSAFE_RISK),(),(),())
    for p in capture.positions:
        if not isinstance(p,PositionEvidence): return OwnershipResult(decide(Outcome.REJECT_MALFORMED_EVIDENCE),(),(),())
        if p.magic is None or isinstance(p.magic,bool): return OwnershipResult(decide(Outcome.REJECT_UNTRUSTED),(),(),())
        if p.account_id!=expected_account: return OwnershipResult(decide(Outcome.REJECT_ACCOUNT_MISMATCH),(),(),())
        if p.server_id!=expected_server: return OwnershipResult(decide(Outcome.REJECT_SERVER_MISMATCH),(),(),())
        if p.evidence_class is not EvidenceClass.B_LOCAL: return OwnershipResult(decide(Outcome.REJECT_UNTRUSTED),(),(),())
        if not valid_sequence(p.sequence): return OwnershipResult(decide(Outcome.REJECT_INVALID_SEQUENCE),(),(),())
        if not valid_timestamp(p.timestamp): return OwnershipResult(decide(Outcome.REJECT_INVALID_TIMESTAMP),(),(),())
        if not validate_content_hash(p).accepted: return OwnershipResult(decide(Outcome.REJECT_TAMPERED_EVIDENCE),(),(),())
    apex=tuple(p for p in capture.positions if p.magic==2002)
    foreign=tuple(p for p in capture.positions if p.magic!=2002 and p.symbol==target_symbol)
    other=tuple(p for p in capture.positions if p.magic!=2002 and p.symbol!=target_symbol)
    if mode in {"NETTING","RETAIL_NETTING"} and foreign:
        return OwnershipResult(decide(Outcome.REJECT_UNSAFE_RISK),apex,foreign,other)
    return OwnershipResult(decide(),apex,foreign,other)
