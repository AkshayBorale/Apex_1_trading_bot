from dataclasses import dataclass
from .completeness import validate_completeness
from .models import Outcome, decide, PositionCapture, EvidenceClass

@dataclass(frozen=True)
class OwnershipResult:
    decision:object; apex_positions:tuple; foreign_target:tuple; foreign_other_symbols:tuple
    @property
    def may_open(self):
        # Foreign-only positions do not claim APEX ownership in hedging mode;
        # netting mode rejects target-symbol foreign exposure in the decision.
        return self.decision.accepted and not self.apex_positions

def classify_positions(margin_mode,target_symbol,capture,expected_account,expected_server):
    if not isinstance(capture,PositionCapture) or validate_completeness(capture.completeness).outcome is not Outcome.ACCEPT_FOR_SYNTHETIC_TEST:
        return OwnershipResult(decide(Outcome.REJECT_INCOMPLETE),(),(),())
    if capture.account_id!=expected_account: return OwnershipResult(decide(Outcome.REJECT_ACCOUNT_MISMATCH),(),(),())
    if capture.server_id!=expected_server: return OwnershipResult(decide(Outcome.REJECT_SERVER_MISMATCH),(),(),())
    mode=str(margin_mode).upper()
    if mode not in {"HEDGING","RETAIL_HEDGING","NETTING","RETAIL_NETTING"}:
        return OwnershipResult(decide(Outcome.REJECT_UNSAFE_RISK),(),(),())
    if any(p.magic is None or isinstance(p.magic,bool) for p in capture.positions):
        return OwnershipResult(decide(Outcome.REJECT_UNTRUSTED),(),(),())
    if any((p.account_id,p.server_id)!=(capture.account_id,capture.server_id) for p in capture.positions):
        return OwnershipResult(decide(Outcome.REJECT_ACCOUNT_MISMATCH if any(p.account_id!=capture.account_id for p in capture.positions) else Outcome.REJECT_SERVER_MISMATCH),(),(),())
    if any(p.evidence_class is not EvidenceClass.B_LOCAL for p in capture.positions):
        return OwnershipResult(decide(Outcome.REJECT_UNTRUSTED),(),(),())
    apex=tuple(p for p in capture.positions if p.magic==2002)
    foreign=tuple(p for p in capture.positions if p.magic!=2002 and p.symbol==target_symbol)
    other=tuple(p for p in capture.positions if p.magic!=2002 and p.symbol!=target_symbol)
    if mode in {"NETTING","RETAIL_NETTING"} and foreign:
        return OwnershipResult(decide(Outcome.REJECT_UNSAFE_RISK),apex,foreign,other)
    return OwnershipResult(decide(),apex,foreign,other)
