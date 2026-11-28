"""Offline outcome measurement of a proposed structure (STRAT-03).

Input integrity
---------------
Before any outcome is calculated the *entire* forward sequence is validated:

* same symbol as the signal;
* M1 timeframe and COMPLETE status;
* valid, positive OHLC (enforced by ``MarketCandle``);
* timezone-aware UTC timestamps;
* strict chronological order with no duplicates or overlaps;
* no candle starting before the signal's evaluation time.

A candle that began before the signal is rejected even if it ended after it:
including it would silently mix pre-entry price movement into the outcome.
Invalid data is rejected, never sorted into apparently valid data.

Intrabar ambiguity
------------------
If the stop and target are both touched inside one M1 candle the result is
``BOTH_SAME_CANDLE`` and is scored as a stop.  OHLC data cannot reconstruct the
true tick sequence, so the conservative assumption is used throughout.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, Sequence, Tuple

from ...market_data.clock import require_utc
from ...market_data.models import CandleStatus, MarketCandle
from ..enums import Direction, OutcomeResult, Session
from ..models import StrategySignal
from ..numeric import ZERO, safe_div


@dataclass(frozen=True)
class TradeOutcome:
    signal_id: str
    candidate_id: str
    symbol: str
    strategy: str
    direction: Direction
    regime: str
    session: Session
    entry: Decimal
    stop: Decimal
    target: Decimal
    risk_distance: Decimal
    result: OutcomeResult
    gross_r_multiple: Decimal
    cost_r: Decimal
    r_multiple: Decimal
    mfe_r: Decimal
    mae_r: Decimal
    bars_held: int
    evaluation_time: datetime
    resolved_at: Optional[datetime] = None

    @property
    def resolved(self) -> bool:
        return self.result in (OutcomeResult.TARGET_FIRST, OutcomeResult.STOP_FIRST,
                               OutcomeResult.BOTH_SAME_CANDLE)

    @property
    def is_win(self) -> bool:
        return self.resolved and self.r_multiple > 0

    @property
    def is_loss(self) -> bool:
        return self.resolved and self.r_multiple < 0


def _is_utc(value: datetime) -> bool:
    return (isinstance(value, datetime) and value.tzinfo is not None
            and value.utcoffset() == timezone.utc.utcoffset(None))


def validate_forward_candles(signal: StrategySignal,
                             forward_candles: Sequence[MarketCandle]) -> Tuple[MarketCandle, ...]:
    """Return the validated sequence or raise ``ValueError`` with a stable code."""
    if not isinstance(signal, StrategySignal):
        raise ValueError("OUTCOME_SIGNAL_REQUIRED")
    if not _is_utc(signal.evaluation_time):
        raise ValueError("OUTCOME_SIGNAL_TIME_NOT_UTC")
    try:
        signal_time = require_utc(signal.evaluation_time)
    except (TypeError, ValueError) as exc:  # pragma: no cover - guarded above
        raise ValueError("OUTCOME_SIGNAL_TIME_NOT_UTC") from exc
    try:
        candles = tuple(forward_candles)
    except TypeError as exc:
        raise ValueError("OUTCOME_SEQUENCE_REQUIRED") from exc

    previous: Optional[MarketCandle] = None
    seen_starts = set()
    for candle in candles:
        if not isinstance(candle, MarketCandle):
            raise ValueError("OUTCOME_CANDLE_REQUIRED")
        if candle.symbol != signal.symbol:
            raise ValueError("OUTCOME_SYMBOL_MISMATCH")
        if candle.timeframe != "M1":
            raise ValueError("OUTCOME_TIMEFRAME_MISMATCH")
        if candle.status is not CandleStatus.COMPLETE:
            raise ValueError("OUTCOME_INCOMPLETE_CANDLE")
        for name in ("open", "high", "low", "close"):
            value = getattr(candle, name)
            if type(value) is not Decimal or not value.is_finite() or value <= 0:
                raise ValueError("OUTCOME_INVALID_OHLC")
        if candle.high < max(candle.open, candle.close, candle.low) or \
                candle.low > min(candle.open, candle.close, candle.high):
            raise ValueError("OUTCOME_INVALID_OHLC")
        if not _is_utc(candle.start_time) or not _is_utc(candle.end_time):
            raise ValueError("OUTCOME_TIMESTAMP_NOT_UTC")
        start = require_utc(candle.start_time)
        end = require_utc(candle.end_time)
        if start < signal_time:
            raise ValueError("OUTCOME_CANDLE_BEFORE_SIGNAL")
        if start in seen_starts:
            raise ValueError("OUTCOME_DUPLICATE_CANDLE")
        seen_starts.add(start)
        if previous is not None:
            prior_end = require_utc(previous.end_time)
            if start < prior_end:
                raise ValueError("OUTCOME_OVERLAP_OR_UNSORTED")
            if start < require_utc(previous.start_time):
                raise ValueError("OUTCOME_OVERLAP_OR_UNSORTED")
        previous = candle
    return candles


def track_outcome(signal: StrategySignal, forward_candles: Sequence[MarketCandle],
                  cost_r: Decimal = ZERO, horizon: int = 60) -> TradeOutcome:
    """Evaluate target-first / stop-first over the validated horizon."""
    if type(cost_r) is not Decimal or not cost_r.is_finite() or cost_r < 0:
        raise ValueError("cost_r must be a non-negative finite Decimal")
    if type(horizon) is not int or horizon <= 0:
        raise ValueError("horizon must be a positive integer")
    candles = validate_forward_candles(signal, forward_candles)[:horizon]

    risk = signal.risk_distance
    entry = signal.entry_reference
    atr_like = risk
    max_favourable = ZERO
    max_adverse = ZERO
    bars = 0
    result = OutcomeResult.NEITHER
    mark = entry
    resolved_at: Optional[datetime] = None
    for index, candle in enumerate(candles, start=1):
        bars = index
        if signal.direction is Direction.BUY:
            max_favourable = max(max_favourable, (candle.high - entry) / atr_like)
            max_adverse = max(max_adverse, (entry - candle.low) / atr_like)
            hit_target = candle.high >= signal.take_profit
            hit_stop = candle.low <= signal.stop_loss
        else:
            max_favourable = max(max_favourable, (entry - candle.low) / atr_like)
            max_adverse = max(max_adverse, (candle.high - entry) / atr_like)
            hit_target = candle.low <= signal.take_profit
            hit_stop = candle.high >= signal.stop_loss
        if hit_target and hit_stop:
            result = OutcomeResult.BOTH_SAME_CANDLE
            resolved_at = candle.end_time
            break
        if hit_stop:
            result = OutcomeResult.STOP_FIRST
            resolved_at = candle.end_time
            break
        if hit_target:
            result = OutcomeResult.TARGET_FIRST
            resolved_at = candle.end_time
            break
        mark = candle.close
    if result is OutcomeResult.TARGET_FIRST:
        gross_r = safe_div(signal.reward_distance, risk, ZERO) or ZERO
    elif result is OutcomeResult.STOP_FIRST:
        gross_r = Decimal("-1")
    elif result is OutcomeResult.BOTH_SAME_CANDLE:
        gross_r = Decimal("-1")
    else:
        gross_r = safe_div(mark - entry, risk, ZERO) if signal.direction is Direction.BUY \
            else safe_div(entry - mark, risk, ZERO)
        gross_r = gross_r or ZERO
    return TradeOutcome(
        signal_id=signal.signal_id,
        candidate_id=signal.candidate_id,
        symbol=signal.symbol,
        strategy=signal.strategy_type.value,
        direction=signal.direction,
        regime=signal.regime.value,
        session=Session.of_hour(require_utc(signal.evaluation_time).hour),
        entry=entry,
        stop=signal.stop_loss,
        target=signal.take_profit,
        risk_distance=risk,
        result=result,
        gross_r_multiple=gross_r,
        cost_r=cost_r,
        r_multiple=gross_r - cost_r,
        mfe_r=max_favourable,
        mae_r=max_adverse,
        bars_held=bars,
        evaluation_time=signal.evaluation_time,
        resolved_at=resolved_at,
    )


def outcomes_from_signals(signals: Sequence[StrategySignal],
                          candles_by_symbol: dict,
                          cost_r_by_symbol: Optional[dict] = None,
                          horizon: int = 60) -> Tuple[TradeOutcome, ...]:
    if not hasattr(candles_by_symbol, "get"):
        raise ValueError("candles_by_symbol must be a mapping")
    outcomes = []
    for signal in signals:
        candles = candles_by_symbol.get(signal.symbol, ())
        cost = (cost_r_by_symbol or {}).get(signal.symbol, ZERO)
        outcomes.append(track_outcome(signal, candles, cost, horizon))
    return tuple(outcomes)


__all__ = [
    "TradeOutcome", "outcomes_from_signals", "track_outcome", "validate_forward_candles",
]
