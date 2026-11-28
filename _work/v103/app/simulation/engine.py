"""Deterministic, offline Trade Simulation Engine.

The engine consumes only validated Strategy Engine signals, validated symbol
metadata, completed M1 quote bars and externally issued risk decisions.  It has
no clock, broker, network, persistence or order path.
"""
from __future__ import annotations

import hashlib
import json
from bisect import bisect_left
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, Mapping, Optional, Sequence, Tuple

from ..market_data.clock import require_utc
from ..market_data.models import SymbolMetadata
from ..strategy.enums import CandidateStatus, Direction
from ..strategy.models import StrategySignal
from .costs import (
    compute_costs, contract_unit_value, gross_pnl, observed_exit_spread,
    spread_price,
)
from .enums import (
    ApprovalOrigin, DataBasis, EventType, GapClassification, PriceBasis,
    RejectionCode, TradeResult,
)
from .market_calendar import (
    MarketCalendar, calendar_covers, calendar_is_closed, validate_calendar,
)
from .models import (
    CostSchedule,
    DataGap,
    QuoteBar,
    RiskApproval,
    SignalRejection,
    SimulatedTrade,
    SimulationConfig,
    SimulationEvent,
    SimulationResult,
)
from .risk import approval_identity_problem

ZERO = Decimal("0")
SUPPORTED_STRATEGY_VERSION = "1.0.1"
SUPPORTED_CONFIG_VERSION = "apex-strategy-config-1.0.1"


def _digest(payload: dict, prefix: str) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         default=str).encode("utf-8")
    return prefix + hashlib.sha256(encoded).hexdigest()[:24]


class TradeSimulationEngine:
    def __init__(self, config: Optional[SimulationConfig] = None):
        self.config = config or SimulationConfig()
        self._reset(ZERO)

    # ── public entry point ───────────────────────────────────────────────
    def run(self, signals: Sequence[StrategySignal],
            bars_by_symbol: Mapping[str, Sequence[QuoteBar]],
            metadata_by_symbol: Mapping[str, SymbolMetadata],
            approvals: Mapping[str, RiskApproval],
            initial_equity: Decimal,
            cost_schedule: Optional[CostSchedule] = None,
            market_calendar: Optional[MarketCalendar] = None) -> SimulationResult:
        if type(initial_equity) is not Decimal or not initial_equity.is_finite() \
                or initial_equity <= 0:
            raise ValueError("initial_equity must be a positive finite Decimal")
        if not isinstance(signals, Sequence):
            raise ValueError("signals must be a sequence")
        for signal in signals:
            if not isinstance(signal, StrategySignal):
                raise ValueError("INVALID_SIGNAL: StrategySignal instances only")
        schedule = cost_schedule or CostSchedule()
        if not isinstance(schedule, CostSchedule):
            raise ValueError("cost_schedule must be a CostSchedule")
        calendar = validate_calendar(market_calendar)
        feed = self._validate_feed(bars_by_symbol)
        metadata = self._validate_metadata(metadata_by_symbol)
        if not hasattr(approvals, "get"):
            raise ValueError("approvals must be a mapping keyed by signal_id")
        self._reset(initial_equity)
        self._schedule = schedule
        self._calendar = calendar

        ordered = sorted(signals, key=lambda item: (item.evaluation_time, item.signal_id))
        for signal in ordered:
            self._process_signal(signal, feed, metadata, approvals)
        events = tuple(sorted(self._events, key=lambda item: (item.timestamp, item.sequence)))
        return SimulationResult(
            config=self.config,
            cost_schedule=schedule,
            initial_equity=initial_equity,
            final_equity=self._equity,
            signals_received=len(ordered),
            trades=tuple(self._trades),
            rejections=tuple(self._rejections),
            events=events,
        )

    simulate = run

    # ── validation ───────────────────────────────────────────────────────
    def _reset(self, equity: Decimal) -> None:
        self._equity = equity
        self._initial_equity = equity
        self._schedule = CostSchedule()
        self._events = []
        self._trades = []
        self._rejections = []
        self._sequence = 0
        self._seen_signals = set()
        self._consumed_intents = set()
        self._realised = []
        self._position_open_until: Optional[datetime] = None
        self._has_open_position = False
        self._trades_by_day: Dict[str, int] = {}
        self._locked_days = set()
        self._cooldown_until: Optional[datetime] = None
        self._consecutive_losses = 0
        self._last_loss_at: Optional[datetime] = None
        self._calendar: Optional[MarketCalendar] = None

    # ── deterministic equity ledger ──────────────────────────────────────
    @staticmethod
    def _utc_day_start(moment: datetime) -> datetime:
        """UTC midnight of the bar's day; no system clock is consulted."""
        return require_utc(moment).replace(hour=0, minute=0, second=0, microsecond=0)

    def _equity_at(self, moment: datetime) -> Decimal:
        """Equity after every trade closed at or before `moment`."""
        stamp = require_utc(moment)
        total = self._initial_equity
        for exit_time, delta in self._realised:
            if exit_time <= stamp:
                total += delta
        return total

    def _equity_before(self, moment: datetime) -> Decimal:
        """Equity at the start of a UTC day (clock time excluded)."""
        stamp = require_utc(moment)
        total = self._initial_equity
        for exit_time, delta in self._realised:
            if exit_time < stamp:
                total += delta
        return total

    @staticmethod
    def _validate_feed(bars_by_symbol) -> Dict[str, Tuple[QuoteBar, ...]]:
        if not isinstance(bars_by_symbol, Mapping):
            raise ValueError("bars_by_symbol must be a mapping")
        feed: Dict[str, Tuple[QuoteBar, ...]] = {}
        for symbol, raw in bars_by_symbol.items():
            if type(symbol) is not str or not symbol:
                raise ValueError("bar mapping keys must be symbol identifiers")
            bars = tuple(raw)
            if any(not isinstance(bar, QuoteBar) for bar in bars):
                raise ValueError("INVALID_MARKET_DATA: QuoteBar values required")
            previous = None
            seen = set()
            for bar in bars:
                if bar.symbol != symbol:
                    raise ValueError("INVALID_MARKET_DATA: bar symbol mismatch")
                if bar.start_time in seen:
                    raise ValueError("INVALID_MARKET_DATA: duplicate bar")
                seen.add(bar.start_time)
                if previous is not None and bar.start_time < previous.end_time:
                    raise ValueError("INVALID_MARKET_DATA: overlapping or unsorted bars")
                previous = bar
            if len({bar.data_basis for bar in bars}) > 1:
                raise ValueError("INVALID_MARKET_DATA: mixed price bases in one feed")
            feed[symbol] = bars
        return feed

    @staticmethod
    def _validate_metadata(metadata_by_symbol) -> Dict[str, SymbolMetadata]:
        if not isinstance(metadata_by_symbol, Mapping):
            raise ValueError("metadata_by_symbol must be a mapping")
        result: Dict[str, SymbolMetadata] = {}
        for symbol, item in metadata_by_symbol.items():
            if not isinstance(item, SymbolMetadata):
                raise ValueError("symbol metadata must be SymbolMetadata values")
            if item.canonical_symbol != symbol:
                raise ValueError("symbol metadata does not match its mapping key")
            result[symbol] = item
        return result

    # ── event helpers ────────────────────────────────────────────────────
    def _emit(self, signal_id: str, symbol: str, timestamp: datetime,
              event_type: EventType, price: Optional[Decimal],
              price_basis: Optional[PriceBasis], detail: str = "",
              source: str = "SIMULATION") -> None:
        stamp = require_utc(timestamp)
        event_id = _digest({
            "sequence": self._sequence, "signal_id": signal_id,
            "type": event_type.value, "timestamp": stamp.isoformat(),
            "price": str(price) if price is not None else None,
            "detail": detail,
        }, "EVT_")
        self._events.append(SimulationEvent(
            event_id=event_id, sequence=self._sequence, signal_id=signal_id,
            symbol=symbol, timestamp=stamp, event_type=event_type,
            price=price, price_basis=price_basis, source=source, detail=detail,
        ))
        self._sequence += 1

    def _reject(self, signal: StrategySignal, code: RejectionCode, detail: str = "",
                timestamp: Optional[datetime] = None) -> None:
        when = timestamp or signal.evaluation_time
        self._rejections.append(SignalRejection(
            signal_id=signal.signal_id, symbol=signal.symbol, timestamp=when,
            reason=code, detail=detail,
        ))
        event_type = (EventType.SIGNAL_EXPIRED if code is RejectionCode.SIGNAL_EXPIRED
                      else EventType.SIGNAL_REJECTED)
        self._emit(signal.signal_id, signal.symbol, when, event_type, None, None,
                   f"{code.value}: {detail}" if detail else code.value,
                   source="STRATEGY_SIGNAL")

    # ── signal processing ────────────────────────────────────────────────
    def _process_signal(self, signal: StrategySignal, feed, metadata, approvals) -> None:
        self._emit(signal.signal_id, signal.symbol, signal.evaluation_time,
                   EventType.SIGNAL_RECEIVED, signal.entry_reference, None,
                   source="STRATEGY_SIGNAL")
        if signal.status is not CandidateStatus.SELECTED:
            self._reject(signal, RejectionCode.INVALID_SIGNAL, "signal is not SELECTED")
            return
        if signal.strategy_version != SUPPORTED_STRATEGY_VERSION or \
                signal.config_version != SUPPORTED_CONFIG_VERSION:
            self._reject(signal, RejectionCode.UNSUPPORTED_VERSION,
                         f"{signal.strategy_version}/{signal.config_version}")
            return
        if signal.quality_grade.value not in ("A", "B"):
            self._reject(signal, RejectionCode.INVALID_SIGNAL, "grade is not A/B")
            return
        if signal.signal_id in self._seen_signals:
            self._reject(signal, RejectionCode.DUPLICATE_SIGNAL, signal.signal_id)
            return
        self._seen_signals.add(signal.signal_id)

        meta = metadata.get(signal.symbol)
        if meta is None:
            self._reject(signal, RejectionCode.UNKNOWN_SYMBOL, signal.symbol)
            return
        if signal.metadata_version is None or signal.metadata_version != meta.version:
            self._reject(signal, RejectionCode.METADATA_MISMATCH,
                         f"{signal.metadata_version!r} != {meta.version!r}")
            return
        bars = feed.get(signal.symbol, ())
        if not bars:
            self._reject(signal, RejectionCode.NO_FORWARD_DATA, "no bars for symbol")
            return
        starts = [bar.start_time for bar in bars]
        index = bisect_left(starts, require_utc(signal.evaluation_time))
        if index >= len(bars):
            self._reject(signal, RejectionCode.NO_FORWARD_DATA, "no forward bar")
            return
        entry_bar = bars[index]
        expiry = require_utc(signal.evaluation_time) + timedelta(
            minutes=self.config.signal_expiry_minutes)
        if entry_bar.start_time > expiry:
            self._reject(signal, RejectionCode.STALE_SIGNAL,
                         f"first forward bar {entry_bar.start_time.isoformat()} after expiry")
            return

        if signal.reward_distance / signal.risk_distance < self.config.min_reward_risk:
            self._reject(signal, RejectionCode.RR_BELOW_MINIMUM,
                         f"{signal.reward_distance / signal.risk_distance}")
            return

        if self._has_open_position or (
                self._position_open_until is not None
                and entry_bar.start_time < self._position_open_until):
            self._reject(signal, RejectionCode.POSITION_ALREADY_OPEN,
                         "one simulated APEX position at a time")
            return

        day = entry_bar.start_time.date().isoformat()
        # The UTC day opens at midnight, not at the first eligible signal.  A
        # position opened on the previous day that closes after midnight is
        # therefore part of this day's drawdown, and the lock stays sticky.
        day_open = self._equity_before(self._utc_day_start(entry_bar.start_time))
        if day in self._locked_days or (
                day_open > 0
                and (day_open - self._equity) / day_open >= self.config.drawdown_fraction):
            self._locked_days.add(day)
            self._reject(signal, RejectionCode.DAILY_DRAWDOWN_LOCK,
                         f"2.0% simulated UTC daily drawdown lock "
                         f"(day_open={day_open}, equity={self._equity})")
            return
        if self._trades_by_day.get(day, 0) >= self.config.max_daily_trades:
            self._reject(signal, RejectionCode.DAILY_TRADE_LIMIT,
                         f"{self.config.max_daily_trades} entries per day")
            return
        if self._cooldown_until is not None and entry_bar.start_time < self._cooldown_until:
            self._reject(signal, RejectionCode.LOSS_STREAK_COOLDOWN,
                         f"cooldown until {self._cooldown_until.isoformat()}")
            return

        approval = approvals.get(signal.signal_id)
        if approval is None:
            self._reject(signal, RejectionCode.RISK_APPROVAL_UNAVAILABLE,
                         "no authoritative risk decision")
            return
        # SIM-07: the origin is an explicit classification label, not a
        # cryptographic proof.  Missing, null, stringly-typed or otherwise
        # invalid origins are rejected before any identity or equity check.
        if not isinstance(approval.origin, ApprovalOrigin):
            self._reject(signal, RejectionCode.RISK_APPROVAL_MISMATCH,
                         "approval origin must be the explicit enum "
                         "OPERATIONAL_FOUNDATION or RESEARCH_SYNTHETIC")
            return
        # SIM-01: signal_id, approval.signal_id and decision.intent_id must agree.
        problem = approval_identity_problem(signal, approval)
        if problem is not None:
            self._reject(signal, RejectionCode.RISK_APPROVAL_MISMATCH, problem)
            return
        if approval.decision.intent_id in self._consumed_intents:
            self._reject(signal, RejectionCode.RISK_APPROVAL_MISMATCH,
                         "decision intent was already consumed by an entry")
            return
        if not approval.decision.approved:
            self._reject(signal, RejectionCode.RISK_REJECTED, approval.decision.reason)
            return
        if approval.approved_at > entry_bar.start_time:
            self._reject(signal, RejectionCode.RISK_APPROVAL_MISMATCH,
                         "approval is future-dated")
            return
        if entry_bar.start_time - approval.approved_at > timedelta(
                minutes=self.config.max_approval_age_minutes):
            self._reject(signal, RejectionCode.STALE_RISK_APPROVAL,
                         "approval is older than the configured age")
            return
        # SIM-05: the approval equity snapshot must be the simulator's own
        # equity basis, both when issued and at the simulated entry.  Any
        # realised change in between makes the snapshot stale: fail closed.
        equity_at_issue = self._equity_at(approval.approved_at)
        entry_equity = self._equity_at(entry_bar.start_time)
        if approval.equity != equity_at_issue or approval.equity != entry_equity:
            self._reject(
                signal, RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH,
                f"approval equity {approval.equity} is not the simulation equity "
                f"at issue ({equity_at_issue}) and entry ({entry_equity})")
            return
        if approval.decision.risk_percent <= 0 or \
                approval.decision.risk_percent > self.config.risk_fixed_percent:
            self._reject(signal, RejectionCode.RISK_EXCEEDS_LIMIT,
                         f"risk_percent={approval.decision.risk_percent}")
            return
        currency = meta.account_currency or meta.profit_currency
        if approval.account_currency != currency:
            self._reject(signal, RejectionCode.RISK_APPROVAL_MISMATCH,
                         f"currency {approval.account_currency!r} != {currency!r}")
            return
        if approval.volume < meta.volume_min or approval.volume > meta.volume_max:
            self._reject(signal, RejectionCode.INVALID_VOLUME, "outside broker min/max")
            return
        steps = (approval.volume - meta.volume_min) / meta.volume_step
        if steps != steps.to_integral_value():
            self._reject(signal, RejectionCode.INVALID_VOLUME, "not aligned to volume_step")
            return

        try:
            unit = contract_unit_value(meta)
        except ValueError as exc:
            self._reject(signal, RejectionCode.METADATA_INCOMPLETE, str(exc))
            return
        entry_price = entry_bar.executable(signal.direction, entering=True).open
        stop_distance = abs(entry_price - signal.stop_loss)
        if stop_distance <= 0:
            self._reject(signal, RejectionCode.INVALID_SIGNAL, "zero stop distance")
            return
        budget = entry_equity * self.config.risk_fraction
        min_risk = meta.volume_min * stop_distance * unit
        if min_risk > budget:
            self._reject(signal, RejectionCode.MIN_LOT_OVERFLOW,
                         f"minimum-lot risk {min_risk} exceeds {budget}")
            return
        risk_amount = approval.volume * stop_distance * unit
        if risk_amount > budget:
            self._reject(signal, RejectionCode.RISK_EXCEEDS_LIMIT,
                         f"stop risk {risk_amount} exceeds {budget}")
            return

        spread = spread_price(entry_bar, self._schedule)
        if spread is None:
            self._reject(signal, RejectionCode.SPREAD_UNAVAILABLE,
                         "no bid/ask and no explicit MID-only spread")
            return
        if spread / stop_distance > self.config.spread_guard:
            self._reject(signal, RejectionCode.SPREAD_GUARD_FAILED,
                         f"{spread / stop_distance} > {self.config.spread_guard}")
            return
        target_distance = (signal.take_profit - entry_price if signal.direction is Direction.BUY
                           else entry_price - signal.take_profit)
        if target_distance <= 0 or target_distance / stop_distance < self.config.min_reward_risk:
            self._reject(signal, RejectionCode.RR_BELOW_MINIMUM,
                         f"actual net geometry {target_distance}/{stop_distance}")
            return

        self._trades_by_day[day] = self._trades_by_day.get(day, 0) + 1
        self._consumed_intents.add(approval.decision.intent_id)
        self._execute(signal, approval, entry_bar, bars[index + 1:], unit,
                      risk_amount, spread, meta.tick_size)

    # ── lifecycle ────────────────────────────────────────────────────────
    def _execute(self, signal: StrategySignal, approval: RiskApproval,
                 entry_bar: QuoteBar, forward: Sequence[QuoteBar], unit: Decimal,
                 risk_amount: Decimal, spread: Decimal, tick_size: Decimal) -> None:
        entry_price = entry_bar.executable(signal.direction, entering=True).open
        entry_time = entry_bar.start_time
        if entry_bar.data_basis is DataBasis.BID_ASK:
            entry_basis = (PriceBasis.ASK if signal.direction is Direction.BUY
                           else PriceBasis.BID)
        else:
            entry_basis = PriceBasis.MID
        self._emit(signal.signal_id, signal.symbol, entry_time, EventType.ENTRY,
                   entry_price, entry_basis, f"volume={approval.volume}",
                   source="SIMULATION")

        result, exit_time, exit_price, observation_bar, bars_held, gap = self._resolve(
            signal, entry_bar, forward)
        if observation_bar is None:
            raise AssertionError("resolution must retain an observation bar")
        # No `exit_bar or entry_bar` fallback: an unresolved trade must use the
        # explicit last valid pre-gap observation, never a post-gap candle.
        close_bar = observation_bar
        exit_spread_value: Optional[Decimal] = None
        if result in (TradeResult.OPEN, TradeResult.DATA_GAP):
            if gap is None:
                raise AssertionError("unresolved resolution must expose gap evidence")
            last = self._last_executable(close_bar, signal.direction)
            unrealised = gross_pnl(signal.direction, entry_price, last,
                                   approval.volume, unit)
            gross = spread_cost = spread_adjusted = ZERO
            commission = swap = slippage = None
            fully = None
            gross_r = spread_adjusted_r = ZERO
            fully_r = None
            unrealised_r = unrealised / risk_amount
            if result is TradeResult.DATA_GAP:
                self._emit(signal.signal_id, signal.symbol, close_bar.end_time,
                           EventType.EXIT_DATA_GAP, last,
                           self._exit_basis(close_bar, signal.direction),
                           f"DATA_GAP[{gap.classification.value}]: {gap.reason}",
                           source="SIMULATION")
            else:
                self._emit(signal.signal_id, signal.symbol, close_bar.end_time,
                           EventType.EXIT_END_OF_DATA, last,
                           self._exit_basis(close_bar, signal.direction),
                           f"INCOMPLETE_COVERAGE: {gap.reason}",
                           source="SIMULATION")
            self._has_open_position = True
            self._position_open_until = None
        else:
            self._emit(signal.signal_id, signal.symbol, exit_time,
                       {TradeResult.STOP: EventType.EXIT_STOP,
                        TradeResult.STOP_GAP: EventType.EXIT_STOP,
                        TradeResult.TARGET: EventType.EXIT_TARGET,
                        TradeResult.TARGET_GAP: EventType.EXIT_TARGET,
                        TradeResult.EXPIRY: EventType.EXIT_EXPIRY}[result],
                       exit_price, self._exit_basis(close_bar, signal.direction),
                       result.value, source="SIMULATION")
            # SIM-04: entry and exit spreads are observed independently.  For
            # BID/ASK the entry mid is reconstructed from the entry observation
            # and the exit mid from the exit observation, so the mid/executable
            # gap is exactly the round-trip spread that is charged.
            exit_spread_value = observed_exit_spread(
                close_bar, schedule=self._schedule)
            if entry_bar.data_basis is DataBasis.BID_ASK:
                entry_half = spread / Decimal(2)
                exit_half = exit_spread_value / Decimal(2)
                entry_mid = (entry_price - entry_half if signal.direction is Direction.BUY
                             else entry_price + entry_half)
                exit_mid = (exit_price + exit_half if signal.direction is Direction.BUY
                            else exit_price - exit_half)
            else:
                entry_mid = entry_price
                exit_mid = exit_price
            gross = gross_pnl(signal.direction, entry_mid, exit_mid,
                              approval.volume, unit)
            executed = gross_pnl(signal.direction, entry_price, exit_price,
                                 approval.volume, unit)
            holding_days = max(0, (exit_time.date() - entry_time.date()).days)
            costs = compute_costs(
                data_basis=entry_bar.data_basis, gross_pnl_value=gross,
                executed_pnl_value=executed, entry_spread=spread,
                exit_spread=exit_spread_value, volume=approval.volume,
                unit_value=unit, tick_size=tick_size, holding_days=holding_days,
                schedule=self._schedule)
            spread_cost = costs.spread_cost
            spread_adjusted = costs.spread_adjusted_pnl
            commission = costs.commission_cost
            swap = costs.swap_cost
            slippage = costs.slippage_cost
            fully = costs.fully_adjusted_pnl
            gross_r = gross / risk_amount
            spread_adjusted_r = spread_adjusted / risk_amount
            fully_r = fully / risk_amount if fully is not None else None
            unrealised_r = None
            account_delta = fully if fully is not None else spread_adjusted
            self._equity += account_delta
            self._realised.append((exit_time, account_delta))
            if account_delta < 0:
                self._consecutive_losses += 1
                self._last_loss_at = exit_time
                if self._consecutive_losses >= self.config.loss_streak_breaker:
                    self._cooldown_until = exit_time + timedelta(
                        minutes=self.config.cooldown_minutes)
            else:
                self._consecutive_losses = 0

        self._trades.append(SimulatedTrade(
            trade_id=_digest({
                "signal_id": signal.signal_id, "entry": entry_time.isoformat(),
                "price": str(entry_price), "volume": str(approval.volume),
            }, "SIM_"),
            signal_id=signal.signal_id,
            candidate_id=signal.candidate_id,
            symbol=signal.symbol,
            strategy=signal.strategy_type.value,
            regime=signal.regime.value,
            grade=signal.quality_grade.value,
            direction=signal.direction,
            entry_time=entry_time,
            signal_evaluation_time=signal.evaluation_time,
            entry_price=entry_price,
            stop_loss=signal.stop_loss,
            take_profit=signal.take_profit,
            volume=approval.volume,
            unit_value=unit,
            risk_amount=risk_amount,
            exit_time=exit_time,
            exit_price=exit_price,
            result=result,
            data_basis=entry_bar.data_basis,
            approximate=entry_bar.approximate,
            gross_pnl=gross,
            spread_cost=spread_cost,
            spread_adjusted_pnl=spread_adjusted,
            commission_cost=commission,
            swap_cost=swap,
            slippage_cost=slippage,
            fully_adjusted_pnl=fully,
            gross_r=gross_r,
            spread_adjusted_r=spread_adjusted_r,
            fully_adjusted_r=fully_r,
            bars_held=bars_held,
            last_price=(last if result in (TradeResult.OPEN, TradeResult.DATA_GAP)
                        else None),
            unrealised_pnl=(unrealised
                            if result in (TradeResult.OPEN, TradeResult.DATA_GAP)
                            else None),
            unrealised_r=(unrealised_r
                          if result in (TradeResult.OPEN, TradeResult.DATA_GAP)
                          else None),
            approval_source=approval.source,
            approval_intent_id=approval.decision.intent_id,
            strategy_version=signal.strategy_version,
            config_version=signal.config_version,
            metadata_version=signal.metadata_version or "UNAVAILABLE",
            source_snapshot_quality=signal.source_snapshot_quality,
            approval_origin=approval.origin.value,
            entry_spread=spread,
            exit_spread=exit_spread_value,
            gap=gap,
        ))
        if result not in (TradeResult.OPEN, TradeResult.DATA_GAP):
            self._has_open_position = False
            self._position_open_until = exit_time

    def _resolve(self, signal: StrategySignal, entry_bar: QuoteBar,
                 forward: Sequence[QuoteBar]):
        entry_price = entry_bar.executable(signal.direction, entering=True).open
        stop = signal.stop_loss
        target = signal.take_profit
        long_side = signal.direction is Direction.BUY
        if long_side:
            if entry_price <= stop:
                return (TradeResult.STOP_GAP, entry_bar.end_time, entry_price,
                        entry_bar, 0, None)
            if entry_price >= target:
                return (TradeResult.TARGET_GAP, entry_bar.end_time, entry_price,
                        entry_bar, 0, None)
        else:
            if entry_price >= stop:
                return (TradeResult.STOP_GAP, entry_bar.end_time, entry_price,
                        entry_bar, 0, None)
            if entry_price <= target:
                return (TradeResult.TARGET_GAP, entry_bar.end_time, entry_price,
                        entry_bar, 0, None)

        expiry = entry_bar.start_time + timedelta(minutes=self.config.max_holding_minutes)
        last_valid_bar = entry_bar
        for offset, bar in enumerate(forward, start=1):
            if bar.start_time - last_valid_bar.start_time > timedelta(minutes=1):
                gap = self._build_gap(last_valid_bar, bar,
                                      detected_at=bar.start_time,
                                      calendar=self._calendar)
                return (TradeResult.DATA_GAP, None, None, last_valid_bar,
                        offset - 1, gap)
            last_valid_bar = bar
            prices = bar.executable(signal.direction, entering=False)
            if long_side:
                if prices.open <= stop:
                    return (TradeResult.STOP_GAP, bar.start_time, prices.open,
                            bar, offset, None)
                if prices.open >= target:
                    return (TradeResult.TARGET_GAP, bar.start_time, prices.open,
                            bar, offset, None)
            else:
                if prices.open >= stop:
                    return (TradeResult.STOP_GAP, bar.start_time, prices.open,
                            bar, offset, None)
                if prices.open <= target:
                    return (TradeResult.TARGET_GAP, bar.start_time, prices.open,
                            bar, offset, None)
            if bar.start_time >= expiry:
                return (TradeResult.EXPIRY, bar.start_time, prices.open, bar,
                        offset, None)
            hit_stop = prices.low <= stop if long_side else prices.high >= stop
            hit_target = prices.high >= target if long_side else prices.low <= target
            if hit_stop and hit_target:
                return (TradeResult.STOP, bar.end_time, stop, bar, offset, None)
            if hit_stop:
                return (TradeResult.STOP, bar.end_time, stop, bar, offset, None)
            if hit_target:
                return (TradeResult.TARGET, bar.end_time, target, bar, offset, None)
        last_bar = forward[-1] if forward else entry_bar
        gap = self._build_incomplete_coverage(last_bar)
        return (TradeResult.OPEN, None, None, last_bar, len(forward), gap)

    def _build_gap(self, last_valid_bar: QuoteBar, first_post_gap_bar: QuoteBar, *,
                   detected_at: datetime,
                   calendar: Optional[MarketCalendar]) -> DataGap:
        expected_next = last_valid_bar.end_time
        first_post = first_post_gap_bar.start_time
        duration = first_post - expected_next
        if duration <= timedelta(0) or duration % timedelta(minutes=1) != timedelta(0):
            raise ValueError("data gap must span a positive whole number of M1 intervals")
        count = int(duration.total_seconds() // 60)
        if count < 1:
            raise ValueError("data gap must miss at least one M1 candle")
        classification, reason, calendar_source = self._classify_gap(
            expected_next, first_post, calendar)
        return DataGap(
            classification=classification,
            detected_at=detected_at,
            reason=reason,
            last_valid_bar=last_valid_bar,
            first_post_gap_bar=first_post_gap_bar,
            expected_next_timestamp=expected_next,
            missing_interval_start=expected_next,
            missing_interval_end=first_post,
            missing_candle_count=count,
            gap_duration=duration,
            calendar_source=calendar_source,
        )

    def _build_incomplete_coverage(self, last_valid_bar: QuoteBar) -> DataGap:
        expected_next = last_valid_bar.end_time
        return DataGap(
            classification=GapClassification.INCOMPLETE_FUTURE_COVERAGE,
            detected_at=expected_next,
            reason=("the available dataset ends before the configured outcome "
                    "horizon is complete; no post-gap price resolves the trade"),
            last_valid_bar=last_valid_bar,
            first_post_gap_bar=None,
            expected_next_timestamp=expected_next,
            missing_interval_start=expected_next,
            missing_interval_end=None,
            missing_candle_count=None,
            gap_duration=None,
            calendar_source=None,
        )

    def _classify_gap(self, expected_next: datetime, first_post: datetime,
                      calendar: Optional[MarketCalendar]):
        if calendar is None:
            return (GapClassification.INTERNAL_DATA_GAP,
                    "no trusted market-calendar metadata; missing M1 "
                    "observations inside the dataset are conservatively an "
                    "internal data gap, not a market closure", None)
        source = calendar.source
        try:
            covered = calendar_covers(calendar, expected_next, first_post)
            if not covered:
                return (GapClassification.UNKNOWN_INTERVAL,
                        f"trusted calendar {source!r} does not cover the "
                        "missing interval; a closure is not assumed", source)
            closed = calendar_is_closed(calendar, expected_next, first_post)
        except Exception as exc:
            return (GapClassification.UNKNOWN_INTERVAL,
                    f"trusted calendar {source!r} could not classify the "
                    f"interval ({type(exc).__name__}); a closure is not assumed",
                    source)
        if closed:
            return (GapClassification.KNOWN_MARKET_CLOSURE,
                    f"trusted calendar {source!r} reports a market closure; the "
                    "position remains unresolved because no recovery policy is "
                    "authorized", source)
        return (GapClassification.INTERNAL_DATA_GAP,
                f"trusted calendar {source!r} reports the market was open; the "
                "missing M1 observations are an internal data gap", source)

    def detect_gaps(self, bars: Sequence[QuoteBar], *,
                    calendar: Optional[MarketCalendar] = None) -> Tuple[DataGap, ...]:
        """Return every internal M1 gap in one chronologically ordered feed.

        This helper is evidence-only: it never resolves or closes a trade.  A
        known closure still produces gap evidence; it is not silently skipped.
        """
        ordered = tuple(bars)
        if not ordered:
            return ()
        if any(not isinstance(bar, QuoteBar) for bar in ordered):
            raise ValueError("INVALID_MARKET_DATA: QuoteBar values required")
        if len({bar.symbol for bar in ordered}) != 1:
            raise ValueError("INVALID_MARKET_DATA: exactly one symbol per feed")
        validated = validate_calendar(calendar)
        gaps: list[DataGap] = []
        seen = set()
        previous: Optional[QuoteBar] = None
        for bar in ordered:
            if bar.start_time in seen:
                raise ValueError("INVALID_MARKET_DATA: duplicate bar")
            seen.add(bar.start_time)
            if previous is not None:
                if bar.start_time < previous.end_time:
                    raise ValueError("INVALID_MARKET_DATA: overlapping or unsorted bars")
                if bar.start_time - previous.start_time > timedelta(minutes=1):
                    gaps.append(self._build_gap(
                        previous, bar, detected_at=bar.start_time,
                        calendar=validated))
            previous = bar
        return tuple(gaps)

    @staticmethod
    def _last_executable(bar: QuoteBar, direction: Direction) -> Decimal:
        return bar.executable(direction, entering=False).close

    @staticmethod
    def _exit_basis(bar: QuoteBar, direction: Direction) -> PriceBasis:
        if bar.data_basis is DataBasis.MID_ONLY:
            return PriceBasis.MID
        return PriceBasis.BID if direction is Direction.BUY else PriceBasis.ASK


__all__ = ["TradeSimulationEngine"]
