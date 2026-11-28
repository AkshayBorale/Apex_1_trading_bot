"""Deterministic offline fixtures for the Trade Simulation Engine tests."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Sequence

from app.models import RiskDecision
from app.simulation.enums import ApprovalOrigin, DataBasis
from app.simulation.models import CostSchedule, Ohlc, QuoteBar, RiskApproval
from app.strategy.enums import (
    CandidateStatus,
    Direction,
    QualityGrade,
    Regime,
    StrategyType,
)
from app.strategy.models import StrategySignal
from tests.strategy.support import DEFAULT_END, metadata

UTC = timezone.utc
SOURCE = "SIMULATION_TEST"


def signal_id_for(symbol: str, direction: Direction, evaluation: datetime,
                  entry: Decimal, stop: Decimal, target: Decimal) -> str:
    payload = f"{symbol}|{direction.value}|{evaluation.isoformat()}|{entry}|{stop}|{target}"
    return "SIG_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def make_signal(symbol: str = "XAUUSD", direction: Direction = Direction.BUY,
                entry: Decimal = Decimal("2000"), stop: Decimal = Decimal("1990"),
                target: Decimal = Decimal("2020"),
                evaluation: datetime = DEFAULT_END,
                strategy: StrategyType = StrategyType.TREND_CONTINUATION,
                regime: Regime = Regime.TREND_BULLISH,
                grade: QualityGrade = QualityGrade.A,
                metadata_version: str = "1",
                signal_id: Optional[str] = None) -> StrategySignal:
    risk = abs(entry - stop)
    reward = abs(target - entry)
    return StrategySignal(
        signal_id=signal_id or signal_id_for(symbol, direction, evaluation, entry, stop, target),
        strategy_version="1.0.1",
        config_version="apex-strategy-config-1.0.1",
        scoring_version="quality-score-1.0.0",
        symbol=symbol,
        strategy_type=strategy,
        direction=direction,
        regime=regime,
        evaluation_time=evaluation,
        source_snapshot_timestamp=evaluation,
        source_snapshot_quality="HEALTHY",
        metadata_version=metadata_version,
        entry_reference=entry,
        stop_loss=stop,
        take_profit=target,
        risk_distance=risk,
        reward_distance=reward,
        reward_risk_ratio=reward / risk,
        quality_score=Decimal("90"),
        quality_grade=grade,
        confirmation_reasons=("TEST",),
        status=CandidateStatus.SELECTED,
        candidate_id="CAND_TEST",
    )


def mid_bar(symbol: str, start: datetime, open_: Decimal, high: Decimal,
            low: Decimal, close: Decimal,
            spread: Decimal = Decimal("0")) -> QuoteBar:
    mid = Ohlc(open_, high, low, close)
    if spread == 0:
        return QuoteBar(symbol, start, start + timedelta(minutes=1), mid=mid,
                        source=SOURCE)
    half = spread / Decimal(2)
    bid = Ohlc(open_ - half, high - half, low - half, close - half)
    ask = Ohlc(open_ + half, high + half, low + half, close + half)
    return QuoteBar(symbol, start, start + timedelta(minutes=1), bid=bid, ask=ask,
                    mid=mid, source=SOURCE)


def bidask_bar(symbol: str, start: datetime, bid: Ohlc, ask: Ohlc) -> QuoteBar:
    return QuoteBar(symbol, start, start + timedelta(minutes=1), bid=bid, ask=ask,
                    source=SOURCE)


def flat_bars(symbol: str, start: datetime, count: int,
              price: Decimal = Decimal("2000"),
              spread: Decimal = Decimal("0")) -> Sequence[QuoteBar]:
    return tuple(mid_bar(symbol, start + timedelta(minutes=index), price, price,
                         price, price, spread) for index in range(count))


def decision(approved: bool = True, risk_percent: float = 0.5,
             reason: str = "approved", intent_id: str = "INTENT") -> RiskDecision:
    return RiskDecision(
        approved=approved, reason=reason, risk_percent=risk_percent,
        daily_drawn_percent=0.0, concurrent_positions=0, trades_today=0,
        loss_streak=0, should_pause=False, foreign_position_blocked=False,
        min_lot_skipped=False, spread_guard_failed=False, symbol_invalid=False,
        intent_id=intent_id,
    )


def approval(signal: StrategySignal, volume: Decimal = Decimal("0.01"),
             equity: Decimal = Decimal("10000"), approved: bool = True,
             risk_percent: float = 0.5, approved_at: Optional[datetime] = None,
             currency: str = "USD", source: str = "TEST_RISK_DECISION",
             intent_id: Optional[str] = None,
             origin: ApprovalOrigin = ApprovalOrigin.RESEARCH_SYNTHETIC,
             signal_id: Optional[str] = None) -> RiskApproval:
    """Synthetic research approval; never Foundation execution authority."""
    return RiskApproval(
        signal_id=signal_id or signal.signal_id,
        decision=decision(approved, risk_percent,
                          intent_id=signal.signal_id if intent_id is None else intent_id),
        volume=volume,
        equity=equity,
        account_currency=currency,
        source=source,
        approved_at=approved_at or signal.evaluation_time,
        origin=origin,
    )


def default_metadata(symbol: str = "XAUUSD"):
    return metadata(symbol)


__all__ = [
    "DATABASE", "approval", "bidask_bar", "decision", "default_metadata",
    "flat_bars", "make_signal", "mid_bar", "signal_id_for",
]

DATABASE = DataBasis
