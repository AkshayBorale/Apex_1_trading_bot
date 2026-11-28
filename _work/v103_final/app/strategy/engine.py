"""Strategy Engine facade. Offline only: no broker, no orders, no clock reads.

Canonical construction (STRAT-02)
---------------------------------
A caller may hold a ``StrategyContext``, but the engine never treats its
derived values (profile, indicators, regime, structure, metadata) as
authoritative.  Every public entry point revalidates the snapshot anchors and
rebuilds the context from the validated M1/M5 series using the configured
symbol profile.  A forged context therefore cannot produce an eligible trade
candidate; it can only reproduce the canonical result or be rejected.

Canonical flow::

    MarketSnapshot validation -> authoritative profile -> M1/M5 series checks
    -> snapshot anchor checks -> indicator recalculation -> regime
    recalculation -> OpportunityScanner
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Mapping, Optional, Sequence, Tuple

from ..market_data.clock import require_utc
from ..market_data.models import MarketSnapshot
from .config import StrategyConfig, default_config
from .enums import RejectionReason
from .market_adapter import (
    MarketDataAdapterError,
    build_context,
    context_from_engine,
    series_from_engine,
)
from .models import Candidate, DecisionTrace, MarketSeries, ScanResult, StrategyContext, StrategySignal
from .opportunity.candidate_ranker import select_candidates
from .opportunity.scanner import OpportunityScanner
from .regime.regime_detector import unknown_regime
from .signals.signal_generator import build_signal


@dataclass(frozen=True)
class MarketScanResult:
    evaluation_time: datetime
    results: Tuple[ScanResult, ...]
    selected: Tuple[Candidate, ...]
    signals: Tuple[StrategySignal, ...]
    no_trade: bool
    notes: Tuple[str, ...] = ()

    def __post_init__(self):
        for name in ("results", "selected", "signals", "notes"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if self.no_trade and self.signals:
            raise ValueError("NO_TRADE cannot carry a signal")

    @property
    def qualified(self) -> Tuple[Candidate, ...]:
        return tuple(item for result in self.results for item in result.qualified)


class StrategyEngine:
    """Deterministic, stateful only for dedupe and watchlist bookkeeping."""

    def __init__(self, config: Optional[StrategyConfig] = None):
        self.config = config or default_config()
        self.scanner = OpportunityScanner(self.config)

    # ── canonical construction ───────────────────────────────────────────
    def _authoritative_profile(self, symbol: str):
        if symbol not in self.config.profiles:
            raise ValueError(f"no strategy profile for symbol {symbol!r}")
        return self.config.profile(symbol)

    def canonical_context(self, ctx: StrategyContext) -> StrategyContext:
        """Rebuild a caller-supplied context from its validated snapshot and series.

        The caller's profile, indicators, regime, structure and metadata are
        discarded.  Only ``snapshot``, ``m1`` and ``m5`` are read.
        """
        if not isinstance(ctx, StrategyContext):
            raise ValueError("StrategyContext required")
        profile = self._authoritative_profile(ctx.symbol)
        return build_context(ctx.snapshot, ctx.m1, ctx.m5, profile, require_eligible=True)

    # ── single instrument ────────────────────────────────────────────────
    def evaluate_context(self, ctx: StrategyContext, select_portfolio: bool = True) -> ScanResult:
        if not isinstance(ctx, StrategyContext):
            raise ValueError("StrategyContext required")
        self._authoritative_profile(ctx.symbol)
        try:
            canonical = self.canonical_context(ctx)
        except MarketDataAdapterError as exc:
            return self._no_trade_result(ctx.snapshot, str(exc))
        return self.scanner.scan(canonical, select_portfolio=select_portfolio)

    def evaluate_symbol(self, snapshot: MarketSnapshot, m1: MarketSeries, m5: MarketSeries,
                        select_portfolio: bool = True) -> ScanResult:
        if not isinstance(snapshot, MarketSnapshot):
            raise ValueError("MarketSnapshot required")
        profile = self._authoritative_profile(snapshot.symbol)
        try:
            ctx = build_context(snapshot, m1, m5, profile, require_eligible=True)
        except MarketDataAdapterError as exc:
            return self._no_trade_result(snapshot, str(exc))
        return self.scanner.scan(ctx, select_portfolio=select_portfolio)

    def evaluate_engine_snapshot(self, market_engine, snapshot: MarketSnapshot,
                                 select_portfolio: bool = True) -> ScanResult:
        if not isinstance(snapshot, MarketSnapshot):
            raise ValueError("MarketSnapshot required")
        profile = self._authoritative_profile(snapshot.symbol)
        try:
            ctx = context_from_engine(market_engine, snapshot, profile, require_eligible=True)
        except MarketDataAdapterError as exc:
            return self._no_trade_result(snapshot, str(exc))
        return self.scanner.scan(ctx, select_portfolio=select_portfolio)

    # ── portfolio ────────────────────────────────────────────────────────
    def evaluate_market(self, items: Mapping[str, Tuple[MarketSnapshot, MarketSeries, MarketSeries]]
                        ) -> MarketScanResult:
        """Evaluate several instruments at one instant and select at most one intent."""
        if not isinstance(items, Mapping) or not items:
            raise ValueError("items must be a non-empty mapping")
        results = []
        times = set()
        for symbol in sorted(items):
            snapshot, m1, m5 = items[symbol]
            if snapshot.symbol != symbol:
                raise ValueError("snapshot symbol does not match the mapping key")
            if not isinstance(m1, MarketSeries) or not isinstance(m5, MarketSeries):
                raise ValueError("M1 and M5 must be MarketSeries")
            if m1.evaluation_time != snapshot.snapshot_timestamp or \
                    m5.evaluation_time != snapshot.snapshot_timestamp:
                raise ValueError("series evaluation time must equal the snapshot time")
            times.add(snapshot.snapshot_timestamp)
            results.append(self.evaluate_symbol(snapshot, m1, m5, select_portfolio=False))
        if len(times) != 1:
            raise ValueError("all instruments must share one evaluation instant")
        evaluation_time = times.pop()
        all_qualified = [item for result in results for item in result.qualified]
        selected, _deferred = select_candidates(all_qualified,
                                                self.config.max_concurrent_positions)
        signals = tuple(build_signal(item) for item in selected)
        return MarketScanResult(
            evaluation_time=evaluation_time,
            results=tuple(results),
            selected=selected,
            signals=signals,
            no_trade=not selected,
            notes=(f"SYMBOLS={len(results)}", f"QUALIFIED={len(all_qualified)}"),
        )

    def evaluate_market_engine(self, market_engine, symbols: Sequence[str],
                               evaluation_time: datetime) -> MarketScanResult:
        cutoff = require_utc(evaluation_time)
        items: Dict[str, Tuple[MarketSnapshot, MarketSeries, MarketSeries]] = {}
        for symbol in symbols:
            snapshot = market_engine.snapshot_at_replay_time(symbol, cutoff)
            m1 = series_from_engine(market_engine, symbol, "M1", cutoff)
            m5 = series_from_engine(market_engine, symbol, "M5", cutoff)
            items[symbol] = (snapshot, m1, m5)
        return self.evaluate_market(items)

    def _no_trade_result(self, snapshot: MarketSnapshot, detail: str) -> ScanResult:
        trace = DecisionTrace(
            symbol=snapshot.symbol,
            evaluation_time=snapshot.snapshot_timestamp,
            strategy=None,
            rejection_reasons=(RejectionReason.DATA_NOT_ELIGIBLE,),
            notes=(detail,),
        )
        return ScanResult(
            symbol=snapshot.symbol,
            evaluation_time=snapshot.snapshot_timestamp,
            regime=unknown_regime(detail),
            traces=(trace,),
            no_trade=True,
            no_trade_reasons=(RejectionReason.DATA_NOT_ELIGIBLE,),
            notes=("DATA_NOT_ELIGIBLE", detail),
        )


__all__ = ["MarketScanResult", "StrategyEngine"]
