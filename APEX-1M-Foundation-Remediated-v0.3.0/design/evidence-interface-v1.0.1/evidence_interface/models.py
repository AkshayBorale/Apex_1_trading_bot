"""Immutable value objects. Untrusted wire input is parsed separately."""
from dataclasses import dataclass
from datetime import date
from .clock import ClockSample
from typing import Mapping, Optional, Tuple
from .enums import EvidenceClass, FailureCode, Outcome, RecoveryState


@dataclass(frozen=True)
class EvidenceEnvelope:
    """Validated-shape envelope; payload_json is canonical immutable JSON text."""
    schema_version: str
    evidence_id: str
    evidence_class: EvidenceClass
    evidence_type: str
    source_id: str
    collector_id: Optional[str]
    collector_version: Optional[str]
    account_id: str
    broker_id: str
    server_id: str
    symbol_id: Optional[str]
    capture_id: str
    capture_timestamp: str
    source_timestamp: Optional[str]
    broker_trade_date: Optional[str]
    sequence_number: int
    high_watermark: int
    surface_id: str
    query_id: Optional[str]
    query_window_start: Optional[str]
    query_window_end: Optional[str]
    pagination_metadata_json: Optional[str]
    completion_metadata_json: str
    record_count: int
    record_ids: Tuple[str, ...]
    payload_json: str
    content_hash: str
    hash_algorithm: str
    signature_metadata_json: Optional[str]
    hmac_metadata_json: Optional[str]
    parent_evidence_ids: Tuple[str, ...]
    validation_context_json: str
    schema_status: str


@dataclass(frozen=True)
class ExpectedIdentity:
    broker_id: str
    server_id: str
    account_id: str
    collector_id: Optional[str]
    symbol_id: Optional[str]
    surface_id: str
    capture_id: Optional[str]
    expected_broker_trade_date: date


@dataclass(frozen=True)
class HistoricalQueryAuthorization:
    authorization_id: str
    policy_id: str
    broker_id: str
    server_id: str
    account_id: str
    surface_id: str
    capture_id: str
    query_start_date: date
    query_end_date: date


@dataclass(frozen=True)
class BrokerDateContext:
    """Trusted consumer context; historical purpose is never taken from the envelope."""
    purpose: str = "CURRENT_DAY"
    expected_broker_trade_date: Optional[date] = None
    historical_authorization: Optional[HistoricalQueryAuthorization] = None
    consumer_purpose: str = "CURRENT_RISK"


@dataclass(frozen=True)
class SurfaceContract:
    evidence_type: str
    surface_id: str
    requires_symbol: bool
    requires_source_timestamp: bool
    requires_broker_trade_date: bool
    order_significant_arrays: bool = True


@dataclass(frozen=True)
class PriorStreamState:
    stream_id: str
    high_watermark: int
    last_timestamp: str
    last_broker_trade_date: str
    evidence_ids: Tuple[str, ...] = ()
    capture_ids: Tuple[str, ...] = ()
    content_hashes: Tuple[str, ...] = ()
    last_validation_timestamp: str = ""


@dataclass(frozen=True)
class ValidationContext:
    expected_identity: ExpectedIdentity
    surface_contract: SurfaceContract
    policy: object
    prior_state: Optional[PriorStreamState]
    clock_sample: ClockSample
    trust_material: Optional[object] = None


@dataclass(frozen=True)
class ValidationResult:
    outcome: Outcome
    accepted: bool
    evidence_id: Optional[str]
    evidence_class: Optional[EvidenceClass]
    policy_version: str
    validated_checks: Tuple[str, ...]
    failed_checks: Tuple[FailureCode, ...]
    diagnostic_reference: str
    recovery_required: bool
    validation_timestamp: str
    safe_diagnostic: Optional[str] = None
    clock_source_id: Optional[str] = None
    clock_sample_id: Optional[str] = None
    clock_uncertainty_ms: Optional[float] = None


@dataclass(frozen=True)
class ValidationPolicy:
    version: str
    max_envelope_bytes: int
    max_record_count: int
    max_page_count: int
    max_string_length: int
    max_nesting_depth: int
    max_age_seconds_by_surface: Mapping[str, int]
    future_skew_seconds: int
    max_cross_surface_skew_seconds: int
    allow_sequence_gaps: bool
    accepted_schema_versions: Tuple[str, ...]
    broker_origin_required: bool
    allow_synthetic_class_a_verification: bool = False


@dataclass(frozen=True)
class FailureDefinition:
    code: FailureCode
    meaning: str
    detection_rule: str
    severity: str
    acceptance_prohibited: bool
    downstream_risk_blocked: bool
    recovery_required: bool
    operator_intervention_required: bool


@dataclass(frozen=True)
class RecoveryEvent:
    prior: RecoveryState
    requested: RecoveryState
    evidence_id: Optional[str] = None
    proof_reference: Optional[str] = None


@dataclass(frozen=True)
class TrustedKey:
    key_id: str
    algorithm: str
    key_bytes: bytes
    trust_origin: str
    status: str
    not_before: str
    not_after: str
    issuer_id: str


@dataclass(frozen=True)
class CollectorRecord:
    collector_id: str
    collector_version: str
    binary_sha256: str
    trust_origin: str
    status: str


@dataclass(frozen=True)
class TrustMaterial:
    signature_keys: Tuple[TrustedKey, ...]
    hmac_keys: Tuple[TrustedKey, ...]
    collectors: Tuple[CollectorRecord, ...]

