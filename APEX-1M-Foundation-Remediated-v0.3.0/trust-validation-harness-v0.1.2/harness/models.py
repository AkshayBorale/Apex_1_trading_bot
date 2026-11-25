"""Immutable synthetic evidence types. Validators, not constructors, classify malformed records."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple

class EvidenceClass(str, Enum):
    A_HYPOTHETICAL="A_BROKER_AUTHENTICATED_HYPOTHETICAL_ONLY"
    B_LOCAL="B_TRUSTED_LOCAL_OBSERVATION"
    C_HMAC="C_LOCAL_HMAC_PROTECTED"
    D_CALLER="D_UNTRUSTED_CALLER_INPUT"

class CostInclusion(str, Enum):
    EXPLICIT="EXPLICIT"
    ALREADY_IN_EXECUTION_PRICE="ALREADY_IN_EXECUTION_PRICE"

class Outcome(str, Enum):
    ACCEPT_FOR_SYNTHETIC_TEST="ACCEPT_FOR_SYNTHETIC_TEST"
    REJECT_UNTRUSTED="REJECT_UNTRUSTED"
    REJECT_STALE="REJECT_STALE"
    REJECT_INCOMPLETE="REJECT_INCOMPLETE"
    REJECT_MISSING_FIELD="REJECT_MISSING_FIELD"
    REJECT_INVALID_SEQUENCE="REJECT_INVALID_SEQUENCE"
    REJECT_INVALID_TIMESTAMP="REJECT_INVALID_TIMESTAMP"
    REJECT_INVALID_DECIMAL="REJECT_INVALID_DECIMAL"
    REJECT_INVALID_COMPLETENESS="REJECT_INVALID_COMPLETENESS"
    REJECT_MALFORMED_EVIDENCE="REJECT_MALFORMED_EVIDENCE"
    REJECT_ACCOUNT_MISMATCH="REJECT_ACCOUNT_MISMATCH"
    REJECT_SERVER_MISMATCH="REJECT_SERVER_MISMATCH"
    REJECT_STREAM_MISMATCH="REJECT_STREAM_MISMATCH"
    REJECT_REPLAY="REJECT_REPLAY"
    REJECT_SEQUENCE_GAP="REJECT_SEQUENCE_GAP"
    REJECT_STATE_ROLLBACK="REJECT_STATE_ROLLBACK"
    REJECT_TAMPERED_EVIDENCE="REJECT_TAMPERED_EVIDENCE"
    REJECT_CONFLICT="REJECT_CONFLICT"
    REJECT_DATE_ROLLOVER="REJECT_DATE_ROLLOVER"
    REJECT_UNSAFE_RISK="REJECT_UNSAFE_RISK"
    REJECT_UNSUPPORTED_CURRENCY="REJECT_UNSUPPORTED_CURRENCY"
    REJECT_COST_MISMATCH="REJECT_COST_MISMATCH"
    REJECT_AUDIT_FAILURE="REJECT_AUDIT_FAILURE"

ORDER=tuple(Outcome)
@dataclass(frozen=True)
class Decision:
    outcome:Outcome
    reasons:Tuple[Outcome,...]
    accepted:bool

def decide(*reasons):
    unique=set(reasons)
    ordered=tuple(reason for reason in ORDER if reason in unique and reason is not Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
    return Decision(ordered[0] if ordered else Outcome.ACCEPT_FOR_SYNTHETIC_TEST,ordered,not ordered)

@dataclass(frozen=True)
class EvidenceContext:
    account_id:str
    server_id:str
    stream:str

@dataclass(frozen=True)
class AccountSnapshot:
    evidence_id:str; account_id:str; server_id:str; currency:str
    balance:Decimal; equity:Decimal; floating_pnl:Decimal
    timestamp:datetime; broker_date:date; sequence:int; payload_hash:str
    evidence_class:EvidenceClass

@dataclass(frozen=True)
class PnlComponent:
    component_id:str; category:str; amount:Decimal; currency:str; source_reference:str
    attribution_reference:str; inclusion_status:CostInclusion=CostInclusion.EXPLICIT

@dataclass(frozen=True)
class PositionEvidence:
    position_id:str; account_id:str; server_id:str; symbol:str; direction:str
    volume:Decimal; magic:Optional[int]; gross_floating:Decimal
    costs:Tuple[PnlComponent,...]; timestamp:datetime; sequence:int; payload_hash:str
    evidence_class:EvidenceClass=EvidenceClass.B_LOCAL
    intent_id:Optional[str]=None; reservation_id:Optional[str]=None

@dataclass(frozen=True)
class DealEvidence:
    deal_id:str; order_id:str; position_id:Optional[str]; intent_id:str; reservation_id:str
    account_id:str; server_id:str; symbol:str; direction:str; volume:Decimal
    timestamp:datetime; sequence:int; payload_hash:str
    evidence_class:EvidenceClass=EvidenceClass.B_LOCAL
    gross:Decimal=Decimal("0"); magic:int=2002; costs:Tuple[PnlComponent,...]=()

@dataclass(frozen=True)
class OrderEvidence:
    order_id:str; intent_id:str; reservation_id:str; account_id:str; server_id:str
    symbol:str; direction:str; volume:Decimal; timestamp:datetime; sequence:int; payload_hash:str
    evidence_class:EvidenceClass=EvidenceClass.B_LOCAL

@dataclass(frozen=True)
class PageEvidence:
    page_id:str; sequence:int; covered_start:datetime; covered_end:datetime; payload_hash:str

@dataclass(frozen=True)
class CompletenessEvidence:
    evidence_id:str; account_id:str; server_id:str; stream:str
    requested_start:datetime; requested_end:datetime; returned_start:datetime; returned_end:datetime
    expected_pages:int; pages:Tuple[PageEvidence,...]; completion_marker:str; final_sequence:int
    snapshot_timestamp:datetime; payload_hash:str=""
    @property
    def pages_received(self): return len(self.pages) if isinstance(self.pages,(tuple,list)) else None
    @property
    def duplicate_page_ids(self):
        if not isinstance(self.pages,(tuple,list)): return False
        ids=[getattr(page,"page_id",None) for page in self.pages]
        return len(ids)!=len(set(ids))

@dataclass(frozen=True)
class Reservation:
    intent_id:str; reservation_id:str; account_id:str; server_id:str; symbol:str
    direction:str; volume:Decimal; created_at:datetime; status:str; magic:int=2002

@dataclass(frozen=True)
class ReconciliationCapture:
    account_id:str; server_id:str; captured_at:datetime; orders:Tuple[OrderEvidence,...]
    deals:Tuple[DealEvidence,...]; positions:Tuple[PositionEvidence,...]
    completeness:Tuple[CompletenessEvidence,...]; sequence:int; payload_hash:str
    capture_id:str="SYNTH_CAPTURE_001"

@dataclass(frozen=True)
class PositionCapture:
    account_id:str; server_id:str; positions:Tuple[PositionEvidence,...]
    completeness:CompletenessEvidence; sequence:int; payload_hash:str
    evidence_id:str="SYNTH_POSITION_CAPTURE_001"; captured_at:Optional[datetime]=None

@dataclass(frozen=True)
class DealCapture:
    account_id:str; server_id:str; deals:Tuple[DealEvidence,...]
    completeness:CompletenessEvidence; sequence:int; payload_hash:str
    evidence_id:str="SYNTH_DEAL_CAPTURE_001"; captured_at:Optional[datetime]=None

@dataclass(frozen=True)
class MarketDataEvidence:
    evidence_id:str; account_id:str; server_id:str; stream:str; symbol:str
    timestamp:datetime; sequence:int; payload_hash:str

@dataclass(frozen=True)
class RolloverEvidence:
    evidence_id:str; account_id:str; server_id:str; prior_date:date; proposed_date:date
    broker_timestamp:datetime; sequence:int; payload_hash:str; evidence_class:EvidenceClass

@dataclass(frozen=True)
class DailyRiskState:
    account_id:str; server_id:str; broker_date:date; day_start_equity:Decimal
    apex_day_start_equity:Decimal; daily_locked:bool; executed_trades:int
    loss_streak:int; cooldown_until:Optional[datetime]

@dataclass(frozen=True)
class RealizedPnlEvidence:
    deal_id:str; account_id:str; server_id:str; magic:int; gross:Decimal; costs:Tuple[PnlComponent,...]
    timestamp:datetime; evidence_class:EvidenceClass

@dataclass(frozen=True)
class FreshnessPolicy:
    account_max_age_seconds:float=60
    positions_max_age_seconds:float=60
    deals_max_age_seconds:float=60
    market_data_max_age_by_symbol:Tuple[Tuple[str,float],...]=(("XAUUSD",5),("BTCUSD",30),("ETHUSD",30))
    fx_max_age_seconds:float=60
