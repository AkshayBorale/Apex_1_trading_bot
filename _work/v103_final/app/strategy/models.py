"""Immutable, validated Strategy Engine domain models (v1.0.0).

Nothing in this module owns capital protection: candidates carry a *proposal*
only. The downstream risk engine retains sole approval authority.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Optional, Tuple

from ..market_data.clock import require_utc
from ..market_data.models import CandleStatus, MarketCandle, MarketSnapshot, SymbolMetadata
from ..market_data.validation import canonical_timestamp
from .config import SymbolProfile
from .enums import (
    BreakoutEntryMode,
    CandidateStatus,
    Direction,
    QualityGrade,
    Regime,
    Requirement,
    EvidenceOutcome,
    RejectionReason,
    StrategyType,
    VolatilityClass,
)
from .numeric import ZERO, safe_div


# ── Evidence and trace ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class Evidence:
    """One explicit, reviewable decision condition."""

    code: str
    requirement: Requirement
    outcome: EvidenceOutcome
    detail: str = ""

    def __post_init__(self):
        if type(self.code) is not str or not self.code or self.code.strip() != self.code:
            raise ValueError("evidence code must be a non-empty identifier")
        if not isinstance(self.requirement, Requirement):
            raise ValueError("evidence requirement must be a Requirement")
        if not isinstance(self.outcome, EvidenceOutcome):
            raise ValueError("evidence outcome must be an EvidenceOutcome")
        if not isinstance(self.detail, str):
            raise ValueError("evidence detail must be a string")

    @property
    def passed(self) -> bool:
        return self.outcome is EvidenceOutcome.PASSED

    @property
    def mandatory_failure(self) -> bool:
        return self.requirement is Requirement.MANDATORY and self.outcome is EvidenceOutcome.FAILED


@dataclass(frozen=True)
class DecisionTrace:
    """Complete 'why' record for one strategy evaluation on one symbol."""

    symbol: str
    evaluation_time: datetime
    strategy: Optional[StrategyType]
    evidence: Tuple[Evidence, ...] = ()
    rejection_reasons: Tuple[RejectionReason, ...] = ()
    notes: Tuple[str, ...] = ()

    def __post_init__(self):
        if type(self.symbol) is not str or not self.symbol:
            raise ValueError("trace symbol required")
        if not isinstance(self.evaluation_time, datetime) or self.evaluation_time.tzinfo is None:
            raise ValueError("trace evaluation_time must be timezone-aware")
        if self.strategy is not None and not isinstance(self.strategy, StrategyType):
            raise ValueError("trace strategy must be a StrategyType or None")
        evidence = tuple(self.evidence)
        if any(not isinstance(item, Evidence) for item in evidence):
            raise ValueError("trace evidence must contain Evidence values")
        reasons = tuple(self.rejection_reasons)
        if any(not isinstance(item, RejectionReason) for item in reasons):
            raise ValueError("trace reasons must be RejectionReason values")
        notes = tuple(self.notes)
        if any(type(item) is not str for item in notes):
            raise ValueError("trace notes must be strings")
        object.__setattr__(self, "evidence", evidence)
        object.__setattr__(self, "rejection_reasons", reasons)
        object.__setattr__(self, "notes", notes)

    @property
    def passed_codes(self) -> Tuple[str, ...]:
        return tuple(item.code for item in self.evidence if item.passed)

    @property
    def failed_codes(self) -> Tuple[str, ...]:
        return tuple(item.code for item in self.evidence if item.outcome is EvidenceOutcome.FAILED)


# ── Indicator-level models ──────────────────────────────────────────────────


@dataclass(frozen=True)
class CandleMetrics:
    body: Decimal
    total_range: Decimal
    upper_wick: Decimal
    lower_wick: Decimal
    body_ratio: Decimal
    close_location: Decimal
    atr_multiple: Optional[Decimal]
    bullish: bool
    high: Optional[Decimal] = None      # absolute levels, for wick-breach checks
    low: Optional[Decimal] = None

    @property
    def upper_wick_ratio(self) -> Decimal:
        return safe_div(self.upper_wick, self.total_range, ZERO)

    @property
    def lower_wick_ratio(self) -> Decimal:
        return safe_div(self.lower_wick, self.total_range, ZERO)


@dataclass(frozen=True)
class StructureAssessment:
    trend: str
    higher_highs: bool
    higher_lows: bool
    lower_highs: bool
    lower_lows: bool
    swing_highs: Tuple[Decimal, ...]
    swing_lows: Tuple[Decimal, ...]
    resistance: Optional[Decimal]
    support: Optional[Decimal]
    confirmed: bool

    def __post_init__(self):
        if self.trend not in ("BULLISH", "BEARISH", "MIXED", "NONE"):
            raise ValueError("invalid structure trend")


@dataclass(frozen=True)
class RangeState:
    valid: bool
    high: Optional[Decimal]
    low: Optional[Decimal]
    width: Optional[Decimal]
    width_atr: Optional[Decimal]
    touches_high: int
    touches_low: int
    age_bars: int
    compressed: bool

    @property
    def mid(self) -> Optional[Decimal]:
        if self.high is None or self.low is None:
            return None
        return (self.high + self.low) / Decimal(2)


@dataclass(frozen=True)
class BreakoutState:
    state: str
    direction: Optional[Direction]
    boundary: Optional[Decimal]
    distance_atr: Optional[Decimal]
    compression: bool
    false_breakout: bool

    def __post_init__(self):
        if self.state not in ("NONE", "SETUP", "CONFIRMED"):
            raise ValueError("invalid breakout state")


@dataclass(frozen=True)
class TrendAssessment:
    direction: str
    strength: Decimal
    ema_bullish: bool
    ema_bearish: bool
    slope_supports: bool
    structure_supports: bool
    vwap_supports: bool
    adx_supports: bool

    def __post_init__(self):
        if self.direction not in ("BULLISH", "BEARISH", "NONE"):
            raise ValueError("invalid trend direction")


@dataclass(frozen=True)
class VolatilityAssessment:
    classification: VolatilityClass
    atr: Optional[Decimal]
    atr_percent: Optional[Decimal]
    baseline_atr_percent: Optional[Decimal]
    ratio: Optional[Decimal]
    shock_confirmed: bool


@dataclass(frozen=True)
class IndicatorSnapshot:
    """Indicators for one completed-candle series at one evaluation instant."""

    timeframe: str
    candle_count: int
    last_close: Optional[Decimal] = None
    ema_fast: Optional[Decimal] = None
    ema_slow: Optional[Decimal] = None
    ema_fast_slope: Optional[Decimal] = None       # per-bar change, ATR-normalised
    ema_slow_slope: Optional[Decimal] = None
    ema_separation_atr: Optional[Decimal] = None
    vwap: Optional[Decimal] = None
    vwap_policy: Optional[str] = None
    atr: Optional[Decimal] = None
    atr_percent: Optional[Decimal] = None
    rsi: Optional[Decimal] = None
    adx: Optional[Decimal] = None
    di_plus: Optional[Decimal] = None
    di_minus: Optional[Decimal] = None
    relative_volume: Optional[Decimal] = None
    volume_median: Optional[Decimal] = None
    volume_basis: str = "UNAVAILABLE"
    structure: Optional[StructureAssessment] = None
    range_state: Optional[RangeState] = None
    breakout: Optional[BreakoutState] = None
    last_candle: Optional[CandleMetrics] = None
    notes: Tuple[str, ...] = ()

    @property
    def ema_separation(self) -> Optional[Decimal]:
        if self.ema_fast is None or self.ema_slow is None:
            return None
        return abs(self.ema_fast - self.ema_slow)

    @property
    def price_above_ema_fast(self) -> Optional[bool]:
        if self.last_close is None or self.ema_fast is None:
            return None
        return self.last_close > self.ema_fast

    @property
    def price_above_vwap(self) -> Optional[bool]:
        if self.last_close is None or self.vwap is None:
            return None
        return self.last_close > self.vwap


@dataclass(frozen=True)
class RegimeAssessment:
    regime: Regime
    volatility: VolatilityAssessment
    confidence: Decimal
    trend: TrendAssessment
    range_state: RangeState
    breakout: BreakoutState
    evidence: Tuple[Evidence, ...] = ()
    notes: Tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.regime, Regime):
            raise ValueError("regime must be a Regime value")
        if not isinstance(self.volatility, VolatilityAssessment):
            raise ValueError("volatility assessment required")
        if not isinstance(self.volatility.classification, VolatilityClass):
            raise ValueError("invalid volatility classification")


# ── Market series and context ───────────────────────────────────────────────


@dataclass(frozen=True)
class MarketSeries:
    """Immutable, strictly validated completed-candle history for one symbol."""

    symbol: str
    timeframe: str
    candles: Tuple[MarketCandle, ...]
    evaluation_time: datetime

    def __post_init__(self):
        if type(self.symbol) is not str or not self.symbol:
            raise ValueError("series symbol required")
        if self.timeframe not in ("M1", "M5"):
            raise ValueError("series timeframe must be M1 or M5")
        candles = tuple(self.candles)
        if any(not isinstance(item, MarketCandle) for item in candles):
            raise ValueError("series must contain MarketCandle values")
        try:
            require_utc(self.evaluation_time)
        except (TypeError, ValueError) as exc:
            raise ValueError("series evaluation_time must be timezone-aware UTC") from exc
        previous = None
        seen_starts = set()
        for candle in candles:
            if candle.symbol != self.symbol:
                raise ValueError("SERIES_SYMBOL_MISMATCH")
            if candle.timeframe != self.timeframe:
                raise ValueError("SERIES_TIMEFRAME_MISMATCH")
            if candle.status is not CandleStatus.COMPLETE:
                raise ValueError("SERIES_INCOMPLETE_CANDLE")
            start = require_utc(candle.start_time)
            end = require_utc(candle.end_time)
            if start in seen_starts:
                raise ValueError("SERIES_DUPLICATE_CANDLE")
            seen_starts.add(start)
            if end > self.evaluation_time:
                raise ValueError("SERIES_FUTURE_CANDLE")
            if previous is not None and start < previous.end_time:
                raise ValueError("SERIES_OVERLAP_OR_UNSORTED")
            previous = candle
        object.__setattr__(self, "candles", candles)

    def __len__(self) -> int:
        return len(self.candles)

    @property
    def last(self) -> Optional[MarketCandle]:
        return self.candles[-1] if self.candles else None

    def last_n(self, count: int) -> Tuple[MarketCandle, ...]:
        if count <= 0:
            return ()
        return self.candles[-count:]

    @property
    def closes(self) -> Tuple[Decimal, ...]:
        return tuple(candle.close for candle in self.candles)

    @property
    def highs(self) -> Tuple[Decimal, ...]:
        return tuple(candle.high for candle in self.candles)

    @property
    def lows(self) -> Tuple[Decimal, ...]:
        return tuple(candle.low for candle in self.candles)

    @property
    def volumes(self) -> Tuple[Optional[Decimal], ...]:
        return tuple(candle.volume for candle in self.candles)


@dataclass(frozen=True)
class StrategyContext:
    """Everything one strategy may read. No clock, no network, no database."""

    symbol: str
    snapshot: MarketSnapshot
    m1: MarketSeries
    m5: MarketSeries
    m1_indicators: IndicatorSnapshot
    m5_indicators: IndicatorSnapshot
    regime: RegimeAssessment
    profile: SymbolProfile
    metadata: SymbolMetadata

    @property
    def evaluation_time(self) -> datetime:
        return self.snapshot.snapshot_timestamp

    @property
    def m1_last(self) -> MarketCandle:
        candle = self.m1.last
        if candle is None:
            raise ValueError("M1 series is empty")
        return candle

    @property
    def m5_last(self) -> MarketCandle:
        candle = self.m5.last
        if candle is None:
            raise ValueError("M5 series is empty")
        return candle

    @property
    def atr(self) -> Decimal:
        value = self.m5_indicators.atr
        if value is None or value <= 0:
            raise ValueError("M5 ATR unavailable")
        return value

    @property
    def tick_size(self) -> Decimal:
        return self.metadata.tick_size

    @property
    def entry_reference(self) -> Decimal:
        """Mid-price convention shared with the risk engine's proposal model."""
        tick = self.snapshot.tick
        if tick is None:
            return self.m1_last.close
        return (tick.bid + tick.ask) / Decimal(2)

    @property
    def spread_price(self) -> Optional[Decimal]:
        tick = self.snapshot.tick
        if tick is None:
            return None
        return tick.ask - tick.bid

    @property
    def spread_ticks(self) -> Optional[Decimal]:
        spread = self.spread_price
        if spread is None:
            return None
        return spread / self.tick_size


# ── Candidates and signals ──────────────────────────────────────────────────


@dataclass(frozen=True)
class ScoreComponent:
    name: str
    weight: Decimal
    value: Optional[Decimal]     # None == missing evidence, contributes nothing
    detail: str = ""


@dataclass(frozen=True)
class Candidate:
    """A discovered opportunity. Never an executed trade and never approved."""

    candidate_id: str
    symbol: str
    strategy: StrategyType
    direction: Direction
    entry_mode: BreakoutEntryMode
    regime: Regime
    evaluation_time: datetime
    confirmation_candle_start: datetime
    entry_reference: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_distance: Decimal
    reward_distance: Decimal
    reward_risk_ratio: Decimal
    quality_score: Decimal
    quality_grade: QualityGrade
    status: CandidateStatus
    net_reward_risk_ratio: Decimal = ZERO
    score_components: Tuple[ScoreComponent, ...] = ()
    evidence: Tuple[Evidence, ...] = ()
    rejection_reasons: Tuple[RejectionReason, ...] = ()
    source_snapshot_timestamp: Optional[datetime] = None
    metadata_version: Optional[str] = None
    source_snapshot_quality: str = "UNAVAILABLE"
    source_snapshot_eligible: bool = False
    breakout_event_id: Optional[str] = None
    strategy_version: str = "1.0.1"
    config_version: str = "apex-strategy-config-1.0.1"
    scoring_version: str = "quality-score-1.0.0"
    notes: Tuple[str, ...] = ()

    def __post_init__(self):
        if type(self.candidate_id) is not str or not self.candidate_id:
            raise ValueError("candidate_id required")
        if not isinstance(self.strategy, StrategyType):
            raise ValueError("candidate strategy required")
        if not isinstance(self.direction, Direction):
            raise ValueError("candidate direction required")
        if not isinstance(self.entry_mode, BreakoutEntryMode):
            raise ValueError("candidate entry_mode required")
        if not isinstance(self.regime, Regime):
            raise ValueError("candidate regime required")
        if not isinstance(self.status, CandidateStatus):
            raise ValueError("candidate status required")
        for name in ("entry_reference", "stop_loss", "take_profit", "risk_distance",
                     "reward_distance", "reward_risk_ratio", "quality_score",
                     "net_reward_risk_ratio"):
            value = getattr(self, name)
            if type(value) is not Decimal or not value.is_finite():
                raise ValueError(f"candidate {name} must be a finite Decimal")
        if self.quality_grade not in tuple(QualityGrade):
            raise ValueError("candidate quality_grade required")
        if self.evaluation_time.tzinfo is None or self.confirmation_candle_start.tzinfo is None:
            raise ValueError("candidate timestamps must be timezone-aware")
        if type(self.source_snapshot_quality) is not str or not self.source_snapshot_quality:
            raise ValueError("candidate source_snapshot_quality required")
        if type(self.source_snapshot_eligible) is not bool:
            raise ValueError("candidate source_snapshot_eligible must be a bool")
        if self.breakout_event_id is not None and (
                type(self.breakout_event_id) is not str or not self.breakout_event_id):
            raise ValueError("candidate breakout_event_id must be a non-empty identifier or None")
        components = tuple(self.score_components)
        if any(not isinstance(item, ScoreComponent) for item in components):
            raise ValueError("score_components must contain ScoreComponent values")
        evidence = tuple(self.evidence)
        if any(not isinstance(item, Evidence) for item in evidence):
            raise ValueError("candidate evidence must contain Evidence values")
        reasons = tuple(self.rejection_reasons)
        if any(not isinstance(item, RejectionReason) for item in reasons):
            raise ValueError("candidate rejection_reasons must be RejectionReason values")
        for name in ("score_components", "evidence", "rejection_reasons", "notes"):
            object.__setattr__(self, name, tuple(getattr(self, name)))

    def with_status(self, status: CandidateStatus,
                    reasons: Optional[Tuple[RejectionReason, ...]] = None) -> "Candidate":
        if not isinstance(status, CandidateStatus):
            raise ValueError("status must be a CandidateStatus")
        merged = self.rejection_reasons if reasons is None else tuple(dict.fromkeys(self.rejection_reasons + tuple(reasons)))
        return replace(self, status=status, rejection_reasons=merged)

    def reject(self, reason: RejectionReason) -> "Candidate":
        return self.with_status(CandidateStatus.REJECTED, (reason,))

    @property
    def is_actionable(self) -> bool:
        return self.status in (CandidateStatus.QUALIFIED, CandidateStatus.SELECTED)

    @property
    def dedupe_key(self) -> Tuple[str, str, str, datetime]:
        return (self.symbol, self.strategy.value, self.direction.value,
                self.confirmation_candle_start)


@dataclass(frozen=True)
class StrategySignal:
    """Final immutable proposal handed to the (unchanged) risk engine."""

    signal_id: str
    strategy_version: str
    config_version: str
    scoring_version: str
    symbol: str
    strategy_type: StrategyType
    direction: Direction
    regime: Regime
    evaluation_time: datetime
    source_snapshot_timestamp: datetime
    source_snapshot_quality: str
    metadata_version: Optional[str]
    entry_reference: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_distance: Decimal
    reward_distance: Decimal
    reward_risk_ratio: Decimal
    quality_score: Decimal
    quality_grade: QualityGrade
    confirmation_reasons: Tuple[str, ...] = ()
    rejection_reasons: Tuple[RejectionReason, ...] = ()
    status: CandidateStatus = CandidateStatus.SELECTED
    candidate_id: str = ""

    def __post_init__(self):
        if type(self.signal_id) is not str or not self.signal_id:
            raise ValueError("signal_id required")
        if not isinstance(self.strategy_type, StrategyType):
            raise ValueError("signal strategy_type required")
        if not isinstance(self.direction, Direction):
            raise ValueError("signal direction required")
        if not isinstance(self.regime, Regime):
            raise ValueError("signal regime required")
        if not isinstance(self.status, CandidateStatus):
            raise ValueError("signal status required")
        for name in ("entry_reference", "stop_loss", "take_profit", "risk_distance",
                     "reward_distance", "reward_risk_ratio", "quality_score"):
            value = getattr(self, name)
            if type(value) is not Decimal or not value.is_finite():
                raise ValueError(f"signal {name} must be a finite Decimal")
        if self.risk_distance <= 0 or self.reward_distance <= 0:
            raise ValueError("signal risk and reward distances must be positive")
        if self.direction is Direction.BUY:
            if not (self.stop_loss < self.entry_reference < self.take_profit):
                raise ValueError("BUY signal requires SL < entry < TP")
        else:
            if not (self.take_profit < self.entry_reference < self.stop_loss):
                raise ValueError("SELL signal requires TP < entry < SL")
        for name in ("evaluation_time", "source_snapshot_timestamp"):
            value = getattr(self, name)
            try:
                require_utc(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"signal {name} must be a timezone-aware UTC datetime") from exc
        if require_utc(self.evaluation_time) != require_utc(self.source_snapshot_timestamp):
            raise ValueError("signal evaluation_time must equal source_snapshot_timestamp")
        if self.source_snapshot_quality != "HEALTHY":
            raise ValueError("signal source_snapshot_quality must be a validated HEALTHY snapshot")
        for name in ("strategy_version", "config_version", "scoring_version"):
            value = getattr(self, name)
            if type(value) is not str or not value or value.strip() != value:
                raise ValueError(f"signal {name} must be a non-empty identifier")
        object.__setattr__(self, "confirmation_reasons", tuple(self.confirmation_reasons))
        object.__setattr__(self, "rejection_reasons", tuple(self.rejection_reasons))


@dataclass(frozen=True)
class ScanResult:
    symbol: str
    evaluation_time: datetime
    regime: RegimeAssessment
    candidates: Tuple[Candidate, ...] = ()
    qualified: Tuple[Candidate, ...] = ()
    selected: Tuple[Candidate, ...] = ()
    not_selected: Tuple[Candidate, ...] = ()
    rejected: Tuple[Candidate, ...] = ()
    traces: Tuple[DecisionTrace, ...] = ()
    no_trade: bool = True
    no_trade_reasons: Tuple[RejectionReason, ...] = ()
    notes: Tuple[str, ...] = ()

    def __post_init__(self):
        for name in ("candidates", "qualified", "selected", "not_selected", "rejected",
                     "traces", "no_trade_reasons", "notes"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if type(self.no_trade) is not bool:
            raise ValueError("no_trade must be a bool")
        if self.selected and self.no_trade:
            raise ValueError("a selected candidate cannot be NO_TRADE")


# ── Deterministic identifiers ───────────────────────────────────────────────


def _digest(payload: dict, length: int = 24) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:length]


def make_candidate_id(symbol: str, strategy: StrategyType, direction: Direction,
                      confirmation_candle_start: datetime, entry_mode: BreakoutEntryMode) -> str:
    """Stable across runs: derived only from deterministic identity fields."""
    return "CAND_" + _digest({
        "symbol": symbol,
        "strategy": strategy.value,
        "direction": direction.value,
        "confirmation": canonical_timestamp(confirmation_candle_start),
        "mode": entry_mode.value,
    })


def make_breakout_event_id(symbol: str, direction: Direction, boundary: Decimal,
                           breakout_candle_start: datetime) -> str:
    """Stable identity for one breakout episode (STRAT-07).

    Derived only from the instrument, direction, broken boundary and the start
    of the *originating* confirmation candle. Continuation candles beyond the
    same boundary are the same event; a genuinely new event has a new candle.
    """
    return "BEV_" + _digest({
        "symbol": symbol,
        "direction": direction.value,
        "boundary": str(boundary),
        "candle": canonical_timestamp(breakout_candle_start),
    })


def make_signal_id(candidate: Candidate) -> str:
    return "SIG_" + _digest({
        "candidate": candidate.candidate_id,
        "symbol": candidate.symbol,
        "strategy": candidate.strategy.value,
        "direction": candidate.direction.value,
        "entry": str(candidate.entry_reference),
        "stop": str(candidate.stop_loss),
        "target": str(candidate.take_profit),
        "strategy_version": candidate.strategy_version,
        "config_version": candidate.config_version,
    })
