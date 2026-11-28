"""Immutable synthetic data models. Financial values are Decimal only."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple


class EvidenceClass(str, Enum):
    BROKER_AUTHENTICATED = "A_BROKER_AUTHENTICATED_HYPOTHETICAL_ONLY"
    TRUSTED_LOCAL_OBSERVATION = "B_TRUSTED_LOCAL_OBSERVATION"
    LOCAL_HMAC_PROTECTED = "C_LOCAL_HMAC_PROTECTED"
    UNTRUSTED_CALLER_INPUT = "D_UNTRUSTED_CALLER_INPUT"


class Outcome(str, Enum):
    ACCEPT_FOR_SYNTHETIC_TEST = "ACCEPT_FOR_SYNTHETIC_TEST"
    REJECT_UNTRUSTED = "REJECT_UNTRUSTED"
    REJECT_STALE = "REJECT_STALE"
    REJECT_INCOMPLETE = "REJECT_INCOMPLETE"
    REJECT_ACCOUNT_MISMATCH = "REJECT_ACCOUNT_MISMATCH"
    REJECT_SERVER_MISMATCH = "REJECT_SERVER_MISMATCH"
    REJECT_CONFLICT = "REJECT_CONFLICT"
    REJECT_REPLAY = "REJECT_REPLAY"
    REJECT_SEQUENCE_GAP = "REJECT_SEQUENCE_GAP"
    REJECT_INVALID_SIGNATURE = "REJECT_INVALID_SIGNATURE"
    REJECT_DATE_ROLLOVER = "REJECT_DATE_ROLLOVER"
    REJECT_UNSAFE_RISK = "REJECT_UNSAFE_RISK"
    REJECT_UNSUPPORTED_CURRENCY = "REJECT_UNSUPPORTED_CURRENCY"
    REJECT_COST_MISMATCH = "REJECT_COST_MISMATCH"
    REJECT_AUDIT_FAILURE = "REJECT_AUDIT_FAILURE"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reasons: Tuple[Outcome, ...] = ()


@dataclass(frozen=True)
class AccountSnapshot:
    evidence_id: str
    account_id: str
    broker_server_id: str
    account_currency: str
    balance: Decimal
    equity: Decimal
    margin: Decimal
    free_margin: Decimal
    floating_pnl: Decimal
    snapshot_timestamp: Optional[datetime]
    broker_timestamp: Optional[datetime]
    broker_trade_date: Optional[date]
    sequence_number: Optional[int]
    completeness_status: str
    evidence_class: EvidenceClass
    source_identifier: str
    payload_hash: str

    def __post_init__(self):
        for name in ("balance", "equity", "margin", "free_margin", "floating_pnl"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite():
                raise ValueError(f"{name} must be a finite Decimal")
        if not self.evidence_id or not self.account_id or not self.broker_server_id:
            raise ValueError("evidence, account, and server identities are required")
        if self.sequence_number is not None and self.sequence_number < 0:
            raise ValueError("sequence_number cannot be negative")


@dataclass(frozen=True)
class PositionSnapshot:
    position_id: str
    account_id: str
    broker_server_id: str
    symbol: str
    direction: str
    volume: Decimal
    entry_price: Decimal
    stop_loss: Optional[Decimal]
    take_profit: Optional[Decimal]
    magic_number: Optional[int]
    floating_pnl: Decimal
    commission: Decimal
    swap: Decimal
    snapshot_timestamp: Optional[datetime]
    sequence_number: Optional[int]
    evidence_id: str

    def __post_init__(self):
        for name in ("volume", "entry_price", "floating_pnl", "commission", "swap"):
            value=getattr(self,name)
            if not isinstance(value,Decimal) or not value.is_finite(): raise ValueError(f"{name} must be finite Decimal")
        if self.stop_loss is not None and (not isinstance(self.stop_loss,Decimal) or not self.stop_loss.is_finite()): raise ValueError("stop_loss must be finite Decimal")
        if self.take_profit is not None and (not isinstance(self.take_profit,Decimal) or not self.take_profit.is_finite()): raise ValueError("take_profit must be finite Decimal")
        if not all((self.position_id,self.account_id,self.broker_server_id,self.symbol,self.evidence_id)): raise ValueError("position identity fields are required")


@dataclass(frozen=True)
class DealEvidence:
    deal_id: str
    order_id: str
    position_id: str
    account_id: str
    broker_server_id: str
    symbol: str
    direction: str
    volume: Decimal
    execution_price: Decimal
    realized_pnl: Decimal
    commission: Decimal
    swap: Decimal
    broker_timestamp: Optional[datetime]
    sequence_number: Optional[int]
    evidence_id: str

    def __post_init__(self):
        for name in ("volume", "execution_price", "realized_pnl", "commission", "swap"):
            value=getattr(self,name)
            if not isinstance(value,Decimal) or not value.is_finite(): raise ValueError(f"{name} must be finite Decimal")
        if not all((self.deal_id,self.order_id,self.account_id,self.broker_server_id,self.symbol,self.evidence_id)): raise ValueError("deal identity fields are required")


@dataclass(frozen=True)
class Reservation:
    intent_id: str
    account_id: str
    symbol: str
    magic_number: int
    status: str
    creation_timestamp: datetime
    reservation_id: str
    evidence_reference: Optional[str]
    reconciliation_status: str

    def __post_init__(self):
        if not all((self.intent_id,self.account_id,self.symbol,self.reservation_id,self.status)): raise ValueError("reservation identity and state are required")


@dataclass(frozen=True)
class SymbolMetadata:
    symbol: str
    base_currency: Optional[str]
    profit_currency: Optional[str]
    account_currency: Optional[str]
    contract_size: Optional[Decimal]
    tick_size: Optional[Decimal]
    tick_value: Optional[Decimal]
    volume_min: Optional[Decimal]
    volume_max: Optional[Decimal]
    volume_step: Optional[Decimal]
    metadata_timestamp: Optional[datetime]
    metadata_source: str
    metadata_sequence: Optional[int]

    def __post_init__(self):
        for name in ("contract_size","tick_size","tick_value","volume_min","volume_max","volume_step"):
            value=getattr(self,name)
            if value is not None and (not isinstance(value,Decimal) or not value.is_finite()): raise ValueError(f"{name} must be finite Decimal")


@dataclass(frozen=True)
class FreshnessPolicy:
    """Synthetic test thresholds, not production recommendations."""
    max_age_seconds: int
    max_future_skew_seconds: int = 0
    consistency_window_seconds: int = 5


@dataclass(frozen=True)
class SyntheticClock:
    now: datetime


@dataclass(frozen=True)
class ScenarioInput:
    test_id: str
    requirement_id: str
    description: str
    synthetic_input: str
    expected: Outcome
    rule: str
    evidence_class: EvidenceClass = EvidenceClass.BROKER_AUTHENTICATED
