"""Immutable, validated models for the offline Trade Simulation Engine."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Mapping, Optional, Tuple

from ..config import (
    LOSS_STREAK_BREAKER,
    MAX_CONCURRENT_POSITIONS,
    MAX_DAILY_DRAWDOWN,
    MAX_DAILY_TRADES,
    RISK_FIXED_PERCENT,
    SPREAD_SL_GUARD_RATIO,
)
from ..market_data.clock import require_utc
from ..market_data.models import CandleStatus, MarketCandle
from ..models import RiskDecision
from ..strategy.enums import Direction
from ..strategy.models import StrategySignal
from .enums import (
    ApprovalOrigin,
    CostStatus,
    DataBasis,
    EventType,
    GapClassification,
    PriceBasis,
    RejectionCode,
    TradeResult,
)


class MissingApprovalOrigin(ValueError):
    """Raised when a RiskApproval is constructed without an explicit origin."""


def _decimal(value, name: str, *, positive: bool = False) -> None:
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")
    if positive and value <= 0:
        raise ValueError(f"{name} must be positive")


def _identity(value, name: str) -> None:
    if type(value) is not str or not value or value.strip() != value:
        raise ValueError(f"{name} must be a non-empty identifier")


@dataclass(frozen=True)
class Ohlc:
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal

    def __post_init__(self):
        for name in ("open", "high", "low", "close"):
            _decimal(getattr(self, name), name, positive=True)
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("invalid OHLC high")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("invalid OHLC low")

    def price(self, field: str) -> Decimal:
        if field not in ("open", "high", "low", "close"):
            raise ValueError("invalid OHLC field")
        return getattr(self, field)


@dataclass(frozen=True)
class QuoteBar:
    """One completed M1 bar with an explicit bid, ask or mid price basis."""

    symbol: str
    start_time: datetime
    end_time: datetime
    bid: Optional[Ohlc] = None
    ask: Optional[Ohlc] = None
    mid: Optional[Ohlc] = None
    source: str = "UNAVAILABLE"
    source_provenance: Tuple[str, ...] = ()

    def __post_init__(self):
        _identity(self.symbol, "bar symbol")
        _identity(self.source, "bar source")
        if not isinstance(self.start_time, datetime) or not isinstance(self.end_time, datetime):
            raise ValueError("bar timestamps must be datetime values")
        start = require_utc(self.start_time)
        end = require_utc(self.end_time)
        if end - start != timedelta(minutes=1):
            raise ValueError("simulation bars must be completed M1 intervals")
        if self.bid is not None and not isinstance(self.bid, Ohlc):
            raise ValueError("bar bid must be Ohlc")
        if self.ask is not None and not isinstance(self.ask, Ohlc):
            raise ValueError("bar ask must be Ohlc")
        if self.mid is not None and not isinstance(self.mid, Ohlc):
            raise ValueError("bar mid must be Ohlc")
        if self.bid is not None and self.ask is not None:
            if (self.ask.open < self.bid.open or self.ask.high < self.bid.high
                    or self.ask.low < self.bid.low or self.ask.close < self.bid.close):
                raise ValueError("ask quotes must not be below bid quotes")
        elif self.mid is None:
            raise ValueError("bar requires BID+ASK or MID prices")
        provenance = tuple(self.source_provenance) or (self.source,)
        if any(type(item) is not str or not item or item.strip() != item for item in provenance):
            raise ValueError("invalid bar source provenance")
        if len(set(provenance)) != len(provenance):
            raise ValueError("duplicate bar source provenance")
        if self.source != "MIXED" and provenance != (self.source,):
            raise ValueError("bar source provenance does not match source")
        if self.source == "MIXED" and (not provenance or "MIXED" in provenance):
            raise ValueError("mixed bar requires concrete source provenance")
        object.__setattr__(self, "source_provenance", provenance)

    @property
    def data_basis(self) -> DataBasis:
        if self.bid is not None and self.ask is not None:
            return DataBasis.BID_ASK
        return DataBasis.MID_ONLY

    @property
    def approximate(self) -> bool:
        return self.data_basis is DataBasis.MID_ONLY

    def mid_price(self, field: str = "close") -> Decimal:
        """Mid reference for accounting, never described as executable BID/ASK."""
        if self.mid is not None:
            return self.mid.price(field)
        if self.bid is not None and self.ask is not None:
            return (self.bid.price(field) + self.ask.price(field)) / Decimal(2)
        raise ValueError("bar has no mid reference")

    def executable(self, direction: Direction, entering: bool) -> Ohlc:
        """Ask for a long entry and short exit; bid for a short entry and long exit."""
        long_side = direction is Direction.BUY
        use_ask = (long_side and entering) or (not long_side and not entering)
        if self.ask is not None and self.bid is not None:
            return self.ask if use_ask else self.bid
        if self.mid is not None:
            return self.mid
        raise ValueError("bar has no usable execution prices")

    @property
    def executable_basis(self) -> PriceBasis:
        if self.bid is not None and self.ask is not None:
            return PriceBasis.ASK
        return PriceBasis.MID

    @classmethod
    def from_mid_candle(cls, candle: MarketCandle) -> "QuoteBar":
        if not isinstance(candle, MarketCandle):
            raise ValueError("MarketCandle required")
        if candle.timeframe != "M1" or candle.status is not CandleStatus.COMPLETE:
            raise ValueError("only completed M1 candles may become simulation bars")
        if candle.price_basis != "MID":
            raise ValueError("from_mid_candle requires a MID-labelled candle")
        return cls(
            symbol=candle.symbol,
            start_time=candle.start_time,
            end_time=candle.end_time,
            mid=Ohlc(candle.open, candle.high, candle.low, candle.close),
            source=candle.source,
            source_provenance=candle.source_provenance,
        )


@dataclass(frozen=True)
class DataGap:
    """Structured evidence for an unresolved M1 interval.

    ``last_valid_bar`` is the latest chronologically accepted candle before the
    gap.  ``first_post_gap_bar`` is retained as subsequent market-data evidence
    only; it is never used as an exit mark or as the last valid pre-gap
    observation.  ``classification`` is conservative by default: a closure is
    only reported when a trusted, explicit calendar says so.
    """

    classification: GapClassification
    detected_at: datetime
    reason: str
    last_valid_bar: Optional[QuoteBar] = None
    first_post_gap_bar: Optional[QuoteBar] = None
    expected_next_timestamp: Optional[datetime] = None
    missing_interval_start: Optional[datetime] = None
    missing_interval_end: Optional[datetime] = None
    missing_candle_count: Optional[int] = None
    gap_duration: Optional[timedelta] = None
    calendar_source: Optional[str] = None

    def __post_init__(self):
        if not isinstance(self.classification, GapClassification):
            raise ValueError("gap classification must be a GapClassification")
        try:
            require_utc(self.detected_at)
        except (TypeError, ValueError) as exc:
            raise ValueError("gap detected_at must be UTC") from exc
        if type(self.reason) is not str or not self.reason.strip():
            raise ValueError("gap reason must be a non-empty string")
        for name in ("expected_next_timestamp", "missing_interval_start",
                     "missing_interval_end"):
            value = getattr(self, name)
            if value is not None:
                try:
                    require_utc(value)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"gap {name} must be UTC") from exc
        if self.last_valid_bar is not None and not isinstance(self.last_valid_bar, QuoteBar):
            raise ValueError("gap last_valid_bar must be a QuoteBar")
        if self.first_post_gap_bar is not None and not isinstance(self.first_post_gap_bar, QuoteBar):
            raise ValueError("gap first_post_gap_bar must be a QuoteBar")
        if self.calendar_source is not None:
            if (type(self.calendar_source) is not str or not self.calendar_source
                    or self.calendar_source.strip() != self.calendar_source):
                raise ValueError("gap calendar_source must be a trusted identifier")
        if self.classification is GapClassification.INCOMPLETE_FUTURE_COVERAGE:
            if self.last_valid_bar is None:
                raise ValueError("incomplete coverage requires the last valid candle")
            if self.first_post_gap_bar is not None:
                raise ValueError("incomplete coverage must not have a post-gap candle")
            expected = self.last_valid_bar.end_time
            if self.expected_next_timestamp != expected:
                raise ValueError("incomplete coverage expected_next_timestamp mismatch")
            if self.missing_interval_start != expected:
                raise ValueError("incomplete coverage missing_interval_start mismatch")
            if self.missing_interval_end is not None:
                raise ValueError("incomplete coverage has no missing interval end")
            if self.missing_candle_count is not None or self.gap_duration is not None:
                raise ValueError("incomplete coverage has no known missing count/duration")
            if self.calendar_source is not None:
                raise ValueError("incomplete coverage cannot name a calendar source")
            return
        if self.last_valid_bar is None or self.first_post_gap_bar is None:
            raise ValueError("a data gap requires the last valid and first post-gap candles")
        expected = self.last_valid_bar.end_time
        first_post = self.first_post_gap_bar.start_time
        if first_post <= expected:
            raise ValueError("first post-gap candle must start after the last valid candle")
        duration = first_post - expected
        count = int(duration.total_seconds() // 60)
        if count < 1 or duration != timedelta(minutes=count):
            raise ValueError("data gap must span a positive whole number of M1 intervals")
        if self.expected_next_timestamp != expected:
            raise ValueError("gap expected_next_timestamp does not match the last valid candle")
        if self.missing_interval_start != expected:
            raise ValueError("gap missing_interval_start does not match the last valid candle")
        if self.missing_interval_end != first_post:
            raise ValueError("gap missing_interval_end does not match the first post-gap candle")
        if self.missing_candle_count != count:
            raise ValueError("gap missing_candle_count is inconsistent")
        if self.gap_duration != duration:
            raise ValueError("gap gap_duration is inconsistent")
        if self.classification is GapClassification.KNOWN_MARKET_CLOSURE:
            if type(self.calendar_source) is not str or not self.calendar_source.strip():
                raise ValueError("known market closure requires a trusted calendar source")

    @property
    def last_valid_candle_timestamp(self) -> Optional[datetime]:
        return self.last_valid_bar.start_time if self.last_valid_bar is not None else None

    @property
    def first_post_gap_timestamp(self) -> Optional[datetime]:
        return self.first_post_gap_bar.start_time if self.first_post_gap_bar is not None else None

    @property
    def data_source(self) -> Optional[str]:
        bar = self.last_valid_bar or self.first_post_gap_bar
        return bar.source if bar is not None else None

    @property
    def source_provenance(self) -> Tuple[str, ...]:
        bar = self.last_valid_bar or self.first_post_gap_bar
        return bar.source_provenance if bar is not None else ()

    def to_dict(self) -> Dict[str, Any]:
        def ohlc(bar_ohlc: Optional[Ohlc]) -> Optional[Dict[str, str]]:
            if bar_ohlc is None:
                return None
            return {
                "open": str(bar_ohlc.open),
                "high": str(bar_ohlc.high),
                "low": str(bar_ohlc.low),
                "close": str(bar_ohlc.close),
            }

        def bar(quote_bar: Optional[QuoteBar]) -> Optional[Dict[str, Any]]:
            if quote_bar is None:
                return None
            return {
                "symbol": quote_bar.symbol,
                "start_time": quote_bar.start_time.isoformat(),
                "end_time": quote_bar.end_time.isoformat(),
                "bid": ohlc(quote_bar.bid),
                "ask": ohlc(quote_bar.ask),
                "mid": ohlc(quote_bar.mid),
                "source": quote_bar.source,
                "source_provenance": list(quote_bar.source_provenance),
            }

        return {
            "classification": self.classification.value,
            "detected_at": self.detected_at.isoformat(),
            "reason": self.reason,
            "last_valid_candle_timestamp": (
                self.last_valid_candle_timestamp.isoformat()
                if self.last_valid_candle_timestamp is not None else None),
            "expected_next_timestamp": (
                self.expected_next_timestamp.isoformat()
                if self.expected_next_timestamp is not None else None),
            "first_post_gap_timestamp": (
                self.first_post_gap_timestamp.isoformat()
                if self.first_post_gap_timestamp is not None else None),
            "missing_interval_start": (
                self.missing_interval_start.isoformat()
                if self.missing_interval_start is not None else None),
            "missing_interval_end": (
                self.missing_interval_end.isoformat()
                if self.missing_interval_end is not None else None),
            "missing_candle_count": self.missing_candle_count,
            "gap_duration_seconds": (
                int(self.gap_duration.total_seconds())
                if self.gap_duration is not None else None),
            "data_source": self.data_source,
            "source_provenance": list(self.source_provenance),
            "calendar_source": self.calendar_source,
            "last_valid_bar": bar(self.last_valid_bar),
            "first_post_gap_bar": bar(self.first_post_gap_bar),
        }


@dataclass(frozen=True)
class CostSchedule:
    """Explicit transaction-cost availability. Missing costs are never zero."""

    mid_spread: Optional[Decimal] = None
    mid_spread_source: str = "UNAVAILABLE"
    commission_per_lot_rt: Optional[Decimal] = None
    commission_source: str = "UNAVAILABLE"
    swap_per_lot_per_day: Optional[Decimal] = None
    swap_source: str = "UNAVAILABLE"
    slippage_ticks_per_side: Optional[Decimal] = None
    slippage_source: str = "UNAVAILABLE"
    spread_multiplier: Decimal = Decimal("1")

    def __post_init__(self):
        for name in ("mid_spread", "commission_per_lot_rt", "swap_per_lot_per_day",
                     "slippage_ticks_per_side"):
            value = getattr(self, name)
            if value is not None:
                _decimal(value, name)
                if value < 0:
                    raise ValueError(f"{name} must not be negative")
        for name in ("mid_spread_source", "commission_source", "swap_source",
                     "slippage_source"):
            _identity(getattr(self, name), name)
        if type(self.spread_multiplier) is not Decimal or not self.spread_multiplier.is_finite() \
                or self.spread_multiplier not in (Decimal("1"), Decimal("2"), Decimal("3")):
            raise ValueError("spread_multiplier must be 1, 2 or 3")

    @property
    def commission(self) -> CostStatus:
        return (CostStatus.AVAILABLE if self.commission_per_lot_rt is not None
                else CostStatus.UNAVAILABLE)

    @property
    def swap(self) -> CostStatus:
        return (CostStatus.AVAILABLE if self.swap_per_lot_per_day is not None
                else CostStatus.UNAVAILABLE)

    @property
    def slippage(self) -> CostStatus:
        return (CostStatus.AVAILABLE if self.slippage_ticks_per_side is not None
                else CostStatus.UNAVAILABLE)

    @property
    def fully_available(self) -> bool:
        return (self.commission is CostStatus.AVAILABLE
                and self.swap is CostStatus.AVAILABLE
                and self.slippage is CostStatus.AVAILABLE)

    @property
    def status(self) -> Dict[str, str]:
        return {
            "spread": "AVAILABLE" if self.mid_spread is not None else "CONDITIONAL_BID_ASK",
            "commission": self.commission.value,
            "swap": self.swap.value,
            "slippage": self.slippage.value,
            "sources": {
                "mid_spread": self.mid_spread_source,
                "commission": self.commission_source,
                "swap": self.swap_source,
                "slippage": self.slippage_source,
            },
        }


@dataclass(frozen=True)
class RiskApproval:
    """An externally issued risk decision consumed by the simulator.

    The simulator never constructs or upgrades an approval.  A caller must
    supply a decision from the Foundation risk engine (or an explicitly labelled
    research policy in synthetic tests/reports).
    """

    signal_id: str
    decision: RiskDecision
    volume: Decimal
    equity: Decimal
    account_currency: str
    source: str
    approved_at: datetime
    origin: ApprovalOrigin = None  # type: ignore[assignment]

    def __post_init__(self):
        _identity(self.signal_id, "approval signal_id")
        if not isinstance(self.decision, RiskDecision):
            raise ValueError("approval decision must be a RiskDecision")
        _decimal(self.volume, "approval volume", positive=True)
        _decimal(self.equity, "approval equity", positive=True)
        _identity(self.account_currency, "approval account_currency")
        _identity(self.source, "approval source")
        try:
            require_utc(self.approved_at)
        except (TypeError, ValueError) as exc:
            raise ValueError("approval approved_at must be UTC") from exc
        if self.origin is None:
            raise MissingApprovalOrigin(
                "approval origin is required; provide "
                "OPERATIONAL_FOUNDATION or RESEARCH_SYNTHETIC explicitly")
        if not isinstance(self.origin, ApprovalOrigin):
            raise ValueError("approval origin must be an ApprovalOrigin")
        if type(self.decision.approved) is not bool:
            raise ValueError("approval decision.approved must be a bool")
        if type(self.decision.intent_id) is not str or not self.decision.intent_id:
            raise ValueError("approval decision.intent_id is required")
        value = self.decision.risk_percent
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise ValueError("approval decision.risk_percent must be numeric")

    def to_dict(self) -> Dict[str, Any]:
        """Serialize without changing the explicit origin classification."""
        return {
            "signal_id": self.signal_id,
            "decision": {
                "approved": self.decision.approved,
                "reason": self.decision.reason,
                "risk_percent": self.decision.risk_percent,
                "daily_drawn_percent": self.decision.daily_drawn_percent,
                "concurrent_positions": self.decision.concurrent_positions,
                "trades_today": self.decision.trades_today,
                "loss_streak": self.decision.loss_streak,
                "should_pause": self.decision.should_pause,
                "foreign_position_blocked": self.decision.foreign_position_blocked,
                "min_lot_skipped": self.decision.min_lot_skipped,
                "spread_guard_failed": self.decision.spread_guard_failed,
                "symbol_invalid": self.decision.symbol_invalid,
                "intent_id": self.decision.intent_id,
            },
            "volume": str(self.volume),
            "equity": str(self.equity),
            "account_currency": self.account_currency,
            "source": self.source,
            "approved_at": self.approved_at.isoformat(),
            "origin": self.origin.value,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RiskApproval":
        """Deserialize and refuse a missing, null, empty or invalid origin."""
        if not isinstance(payload, Mapping):
            raise ValueError("approval payload must be a mapping")
        raw_origin = payload.get("origin")
        if raw_origin is None or raw_origin == "":
            raise MissingApprovalOrigin(
                "approval origin is required; provide "
                "OPERATIONAL_FOUNDATION or RESEARCH_SYNTHETIC explicitly")
        if not isinstance(raw_origin, str):
            raise ValueError("approval origin must be a string")
        try:
            origin = ApprovalOrigin(raw_origin)
        except ValueError as exc:
            raise ValueError(f"invalid approval origin {raw_origin!r}") from exc
        raw_decision = payload.get("decision")
        if not isinstance(raw_decision, Mapping):
            raise ValueError("approval decision must be a mapping")
        decision_value = RiskDecision(
            approved=raw_decision["approved"],
            reason=raw_decision["reason"],
            risk_percent=raw_decision["risk_percent"],
            daily_drawn_percent=raw_decision["daily_drawn_percent"],
            concurrent_positions=raw_decision["concurrent_positions"],
            trades_today=raw_decision["trades_today"],
            loss_streak=raw_decision["loss_streak"],
            should_pause=raw_decision["should_pause"],
            foreign_position_blocked=raw_decision["foreign_position_blocked"],
            min_lot_skipped=raw_decision["min_lot_skipped"],
            spread_guard_failed=raw_decision["spread_guard_failed"],
            symbol_invalid=raw_decision["symbol_invalid"],
            intent_id=raw_decision.get("intent_id", ""),
        )
        return cls(
            signal_id=payload["signal_id"],
            decision=decision_value,
            volume=Decimal(payload["volume"]),
            equity=Decimal(payload["equity"]),
            account_currency=payload["account_currency"],
            source=payload["source"],
            approved_at=datetime.fromisoformat(payload["approved_at"]),
            origin=origin,
        )


@dataclass(frozen=True)
class SimulationConfig:
    """Capital limits mirror the protected constants and cannot be weakened."""

    max_concurrent_positions: int = MAX_CONCURRENT_POSITIONS
    max_daily_trades: int = MAX_DAILY_TRADES
    max_daily_drawdown: float = MAX_DAILY_DRAWDOWN
    risk_fixed_percent: float = RISK_FIXED_PERCENT
    loss_streak_breaker: int = LOSS_STREAK_BREAKER
    spread_sl_guard_ratio: float = SPREAD_SL_GUARD_RATIO
    cooldown_minutes: int = 30
    min_reward_risk: Decimal = Decimal("2.00")
    signal_expiry_minutes: int = 15
    max_holding_minutes: int = 240
    max_approval_age_minutes: int = 15

    def __post_init__(self):
        if self.max_concurrent_positions != MAX_CONCURRENT_POSITIONS:
            raise ValueError("simulation may not alter the protected concurrency limit")
        if self.max_daily_trades != MAX_DAILY_TRADES:
            raise ValueError("simulation may not alter the protected daily trade limit")
        if self.max_daily_drawdown != MAX_DAILY_DRAWDOWN:
            raise ValueError("simulation may not alter the protected daily drawdown limit")
        if self.risk_fixed_percent != RISK_FIXED_PERCENT:
            raise ValueError("simulation may not alter the protected risk per trade")
        if self.loss_streak_breaker != LOSS_STREAK_BREAKER:
            raise ValueError("simulation may not alter the protected loss streak breaker")
        if self.spread_sl_guard_ratio != SPREAD_SL_GUARD_RATIO:
            raise ValueError("simulation may not alter the protected spread guard")
        if self.cooldown_minutes != 30:
            raise ValueError("simulation may not alter the protected 30-minute cooldown")
        if type(self.min_reward_risk) is not Decimal or not self.min_reward_risk.is_finite() \
                or self.min_reward_risk < Decimal("2.0"):
            raise ValueError("minimum reward/risk may be raised but never below 1:2")
        for name in ("signal_expiry_minutes", "max_holding_minutes",
                     "max_approval_age_minutes"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")

    @property
    def risk_fraction(self) -> Decimal:
        return Decimal(str(self.risk_fixed_percent)) / Decimal(100)

    @property
    def drawdown_fraction(self) -> Decimal:
        return Decimal(str(self.max_daily_drawdown)) / Decimal(100)

    @property
    def spread_guard(self) -> Decimal:
        return Decimal(str(self.spread_sl_guard_ratio))


@dataclass(frozen=True)
class SimulationEvent:
    event_id: str
    sequence: int
    signal_id: str
    symbol: str
    timestamp: datetime
    event_type: EventType
    price: Optional[Decimal]
    price_basis: Optional[PriceBasis]
    source: str
    detail: str = ""

    def __post_init__(self):
        _identity(self.event_id, "event_id")
        _identity(self.signal_id, "event signal_id")
        _identity(self.symbol, "event symbol")
        _identity(self.source, "event source")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("event sequence must be a non-negative integer")
        try:
            require_utc(self.timestamp)
        except (TypeError, ValueError) as exc:
            raise ValueError("event timestamp must be UTC") from exc
        if not isinstance(self.event_type, EventType):
            raise ValueError("event_type must be an EventType")
        if self.price is not None:
            _decimal(self.price, "event price", positive=True)
        if self.price_basis is not None and not isinstance(self.price_basis, PriceBasis):
            raise ValueError("event price_basis must be a PriceBasis")
        if type(self.detail) is not str:
            raise ValueError("event detail must be a string")


@dataclass(frozen=True)
class SimulatedTrade:
    trade_id: str
    signal_id: str
    candidate_id: str
    symbol: str
    strategy: str
    regime: str
    grade: str
    direction: Direction
    entry_time: datetime
    signal_evaluation_time: datetime
    entry_price: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    volume: Decimal
    unit_value: Decimal
    risk_amount: Decimal
    exit_time: Optional[datetime]
    exit_price: Optional[Decimal]
    result: TradeResult
    data_basis: DataBasis
    approximate: bool
    gross_pnl: Decimal
    spread_cost: Decimal
    spread_adjusted_pnl: Decimal
    commission_cost: Optional[Decimal]
    swap_cost: Optional[Decimal]
    slippage_cost: Optional[Decimal]
    fully_adjusted_pnl: Optional[Decimal]
    gross_r: Decimal
    spread_adjusted_r: Decimal
    fully_adjusted_r: Optional[Decimal]
    bars_held: int
    last_price: Optional[Decimal]
    unrealised_pnl: Optional[Decimal]
    unrealised_r: Optional[Decimal]
    approval_source: str
    approval_intent_id: str
    strategy_version: str
    config_version: str
    metadata_version: str
    source_snapshot_quality: str
    approval_origin: str
    entry_spread: Optional[Decimal] = None
    exit_spread: Optional[Decimal] = None
    gap: Optional[DataGap] = None

    def __post_init__(self):
        for name in ("trade_id", "signal_id", "symbol", "strategy", "regime", "grade",
                     "approval_source", "approval_intent_id", "strategy_version",
                     "config_version", "metadata_version", "source_snapshot_quality",
                     "approval_origin"):
            _identity(getattr(self, name), name)
        if self.candidate_id and (type(self.candidate_id) is not str
                                  or self.candidate_id.strip() != self.candidate_id):
            raise ValueError("candidate_id must be a non-empty identifier or empty")
        if not isinstance(self.direction, Direction):
            raise ValueError("trade direction required")
        if not isinstance(self.result, TradeResult):
            raise ValueError("trade result required")
        if not isinstance(self.data_basis, DataBasis):
            raise ValueError("trade data_basis required")
        if type(self.approximate) is not bool:
            raise ValueError("trade approximate flag must be a bool")
        if type(self.bars_held) is not int or self.bars_held < 0:
            raise ValueError("bars_held must be a non-negative integer")
        for name in ("entry_time", "signal_evaluation_time"):
            try:
                require_utc(getattr(self, name))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"trade {name} must be UTC") from exc
        if self.exit_time is not None:
            try:
                require_utc(self.exit_time)
            except (TypeError, ValueError) as exc:
                raise ValueError("trade exit_time must be UTC") from exc
        for name in ("entry_price", "stop_loss", "take_profit", "volume", "unit_value",
                     "risk_amount", "gross_pnl", "spread_cost", "spread_adjusted_pnl",
                     "gross_r", "spread_adjusted_r"):
            _decimal(getattr(self, name), name)
        if self.exit_price is not None:
            _decimal(self.exit_price, "exit_price", positive=True)
        for name in ("entry_spread", "exit_spread"):
            value = getattr(self, name)
            if value is not None:
                _decimal(value, name)
                if value < 0:
                    raise ValueError(f"{name} must not be negative")
        if self.gap is not None and not isinstance(self.gap, DataGap):
            raise ValueError("trade gap must be a DataGap")
        if self.result in (TradeResult.OPEN, TradeResult.DATA_GAP):
            if self.gap is None:
                raise ValueError("an unresolved trade requires gap evidence")
            if self.exit_time is not None or self.exit_price is not None:
                raise ValueError("an unresolved trade must not have an exit")
            if self.last_price is None:
                raise ValueError("an unresolved trade requires the last valid observation")
            if self.unrealised_pnl is None or self.unrealised_r is None:
                raise ValueError("an unresolved trade requires unrealised P&L/R")
            if self.result is TradeResult.DATA_GAP:
                if self.gap.classification is GapClassification.INCOMPLETE_FUTURE_COVERAGE:
                    raise ValueError("DATA_GAP cannot be incomplete future coverage")
            elif self.gap.classification is not GapClassification.INCOMPLETE_FUTURE_COVERAGE:
                raise ValueError("OPEN must be incomplete future coverage")
        else:
            if self.gap is not None:
                raise ValueError("a resolved trade must not carry gap evidence")
            if self.exit_time is None or self.exit_price is None:
                raise ValueError("a resolved trade requires an exit time and price")
            if (self.last_price is not None or self.unrealised_pnl is not None
                    or self.unrealised_r is not None):
                raise ValueError("a resolved trade must not report unrealised fields")

    @property
    def resolved(self) -> bool:
        return self.result.resolved

    @property
    def net_pnl(self) -> Decimal:
        """Fully adjusted when every cost is available, otherwise spread adjusted."""
        return (self.fully_adjusted_pnl if self.fully_adjusted_pnl is not None
                else self.spread_adjusted_pnl)

    @property
    def net_r(self) -> Decimal:
        return (self.fully_adjusted_r if self.fully_adjusted_r is not None
                else self.spread_adjusted_r)

    @property
    def is_win(self) -> bool:
        return self.resolved and self.net_pnl > 0

    @property
    def is_loss(self) -> bool:
        return self.resolved and self.net_pnl < 0


@dataclass(frozen=True)
class SignalRejection:
    signal_id: str
    symbol: str
    timestamp: datetime
    reason: RejectionCode
    detail: str = ""

    def __post_init__(self):
        _identity(self.signal_id, "rejection signal_id")
        _identity(self.symbol, "rejection symbol")
        if not isinstance(self.reason, RejectionCode):
            raise ValueError("rejection reason must be a RejectionCode")
        try:
            require_utc(self.timestamp)
        except (TypeError, ValueError) as exc:
            raise ValueError("rejection timestamp must be UTC") from exc
        if type(self.detail) is not str:
            raise ValueError("rejection detail must be a string")


@dataclass(frozen=True)
class SimulationResult:
    config: SimulationConfig
    cost_schedule: CostSchedule
    initial_equity: Decimal
    final_equity: Decimal
    signals_received: int
    trades: Tuple[SimulatedTrade, ...]
    rejections: Tuple[SignalRejection, ...]
    events: Tuple[SimulationEvent, ...]

    def __post_init__(self):
        _decimal(self.initial_equity, "initial_equity", positive=True)
        _decimal(self.final_equity, "final_equity")
        if type(self.signals_received) is not int or self.signals_received < 0:
            raise ValueError("signals_received must be non-negative")
        for name in ("trades", "rejections", "events"):
            object.__setattr__(self, name, tuple(getattr(self, name)))

    @property
    def entries(self) -> Tuple[SimulatedTrade, ...]:
        return self.trades

    @property
    def resolved_trades(self) -> Tuple[SimulatedTrade, ...]:
        return tuple(item for item in self.trades if item.resolved)

    @property
    def unresolved_trades(self) -> Tuple[SimulatedTrade, ...]:
        return tuple(item for item in self.trades if not item.resolved)

    def digest(self) -> str:
        """Stable identity of the decisions and trades in this run.

        The payload binds approval provenance (`approval_source`,
        `approval_intent_id`, `approval_origin`) per trade, so two runs that
        differ only in which approval authority authorised the trade cannot
        produce the same digest.  The origin is a recorded classification
        label, not a cryptographic proof of who created the approval.
        """
        payload = {
            "initial_equity": str(self.initial_equity),
            "final_equity": str(self.final_equity),
            "signals_received": self.signals_received,
            "trades": [
                {
                    "trade_id": item.trade_id,
                    "signal_id": item.signal_id,
                    "approval_source": item.approval_source,
                    "approval_intent_id": item.approval_intent_id,
                    "approval_origin": item.approval_origin,
                    "entry_time": item.entry_time.isoformat(),
                    "entry_price": str(item.entry_price),
                    "stop_loss": str(item.stop_loss),
                    "take_profit": str(item.take_profit),
                    "exit_time": item.exit_time.isoformat() if item.exit_time else None,
                    "exit_price": str(item.exit_price) if item.exit_price is not None else None,
                    "result": item.result.value,
                    "volume": str(item.volume),
                    "gross_pnl": str(item.gross_pnl),
                    "spread_adjusted_pnl": str(item.spread_adjusted_pnl),
                    "last_price": (str(item.last_price)
                                   if item.last_price is not None else None),
                    "unrealised_pnl": (str(item.unrealised_pnl)
                                       if item.unrealised_pnl is not None else None),
                    "gap": item.gap.to_dict() if item.gap is not None else None,
                }
                for item in self.trades
            ],
            "rejections": [
                {
                    "signal_id": item.signal_id,
                    "timestamp": item.timestamp.isoformat(),
                    "reason": item.reason.value,
                }
                for item in self.rejections
            ],
            "events": [
                {
                    "event_id": item.event_id,
                    "sequence": item.sequence,
                    "signal_id": item.signal_id,
                    "timestamp": item.timestamp.isoformat(),
                    "type": item.event_type.value,
                }
                for item in self.events
            ],
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             default=str).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


__all__ = [
    "CostSchedule", "DataGap", "Ohlc", "QuoteBar", "RiskApproval",
    "SignalRejection", "SimulatedTrade", "SimulationConfig", "SimulationEvent",
    "SimulationResult",
]
