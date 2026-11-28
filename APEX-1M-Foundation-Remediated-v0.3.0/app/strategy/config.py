"""Immutable Strategy Engine configuration and symbol profiles (v1.0.0).

ALL numeric defaults below are **PROVISIONAL**. They are engineering starting
points, not optimised or validated parameters. ``PROFILE_STATUS`` records this
so no report can present them as proven.

Capital-protection limits are *imported* from ``app.config`` rather than
restated: the Strategy Engine proposes structure and can never re-declare,
weaken or override the protected 0.5% / 2.0% / 1-position / 5-trade / 20%
spread-to-stop policy.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType
from typing import Dict, Mapping, Tuple

from ..config import (
    LOSS_STREAK_BREAKER,
    MAX_CONCURRENT_POSITIONS,
    MAX_DAILY_DRAWDOWN,
    MAX_DAILY_TRADES,
    RISK_FIXED_PERCENT,
    SPREAD_SL_GUARD_RATIO,
)
from .enums import BreakoutEntryMode, Regime, StrategyType
from .numeric import ONE, ZERO

STRATEGY_VERSION = "1.0.1"
CONFIG_VERSION = "apex-strategy-config-1.0.1"
SCORING_VERSION = "quality-score-1.0.0"
PROFILE_STATUS = "PROVISIONAL"

# STRAT-11: the current XAUUSD implementation resets on the UTC calendar date.
# That is a UTC calendar day, not a broker/venue trading session, so it is named
# explicitly. No session timezone or opening time is invented offline.
VWAP_POLICIES = ("UTC_CALENDAR_DAY", "ROLLING_24H", "ROLLING_BARS")
VWAP_POLICY_STATUS = "UTC_CALENDAR_DAY is an explicit UTC calendar-day reset, not a venue session"
VOLUME_BASIS_TRADED = "TRADED_VOLUME"
VOLUME_BASIS_TICK = "TICK_VOLUME_PROXY"
VOLUME_BASIS_UNAVAILABLE = "UNAVAILABLE"

# Read-only mirror of the protected capital limits for documentation/tests.
CAPITAL_PROTECTION = MappingProxyType({
    "risk_fixed_percent": RISK_FIXED_PERCENT,
    "max_daily_drawdown": MAX_DAILY_DRAWDOWN,
    "max_concurrent_positions": MAX_CONCURRENT_POSITIONS,
    "max_daily_trades": MAX_DAILY_TRADES,
    "loss_streak_breaker": LOSS_STREAK_BREAKER,
    "spread_sl_guard_ratio": SPREAD_SL_GUARD_RATIO,
})


def _positive_int(value, name: str) -> None:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def _non_negative_int(value, name: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _decimal_in(value, name: str, low: Decimal, high: Decimal) -> None:
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")
    if value < low or value > high:
        raise ValueError(f"{name} must lie in [{low}, {high}]")


@dataclass(frozen=True)
class SymbolProfile:
    """Per-instrument behaviour. Never carries contract size, tick value, lot
    size, pip value, account currency or broker suffix: those come from the
    validated ``SymbolMetadata`` supplied by the Market Data Engine."""

    symbol: str
    enabled_strategies: Tuple[StrategyType, ...]
    ema_fast_period: int = 20
    ema_slow_period: int = 50
    atr_period: int = 14
    rsi_period: int = 14
    adx_period: int = 14
    vwap_policy: str = "UTC_CALENDAR_DAY"
    vwap_rolling_bars: int = 240
    volume_basis: str = VOLUME_BASIS_TICK
    volume_window: int = 20
    min_relative_volume: Decimal = Decimal("1.00")
    swing_lookback: int = 2
    structure_lookback: int = 40
    range_lookback: int = 24
    range_min_width_atr: Decimal = Decimal("1.50")
    range_max_width_atr: Decimal = Decimal("6.00")
    range_min_touches: int = 2
    range_tolerance_atr: Decimal = Decimal("0.30")
    consolidation_max_width_atr: Decimal = Decimal("2.20")
    consolidation_min_age: int = 6
    breakout_buffer_atr: Decimal = Decimal("0.15")
    breakout_min_body_ratio: Decimal = Decimal("0.55")
    breakout_min_close_location: Decimal = Decimal("0.65")
    breakout_max_opposing_wick_ratio: Decimal = Decimal("0.45")
    max_entry_extension_atr: Decimal = Decimal("1.50")
    momentum_max_extension_atr: Decimal = Decimal("2.50")
    max_candle_atr_multiple: Decimal = Decimal("3.00")
    max_breakout_candle_atr: Decimal = Decimal("4.00")
    pullback_zone_atr: Decimal = Decimal("0.65")
    momentum_min_body_ratio: Decimal = Decimal("0.60")
    momentum_min_close_location: Decimal = Decimal("0.70")
    momentum_max_opposing_wick_ratio: Decimal = Decimal("0.35")
    retest_tolerance_atr: Decimal = Decimal("0.40")
    retest_lookback: int = 24
    stop_buffer_atr: Decimal = Decimal("0.15")
    min_stop_atr: Decimal = Decimal("0.20")
    max_stop_atr: Decimal = Decimal("3.00")
    min_reward_risk: Decimal = Decimal("2.00")
    # Projection target when no structural obstacle exists. 3R gross is the
    # PROVISIONAL minimum that still clears a 1:2 NET gate after spread costs.
    target_r_multiple: Decimal = Decimal("3.00")
    spread_limit_ticks: Decimal = Decimal("40")
    atr_high_multiple: Decimal = Decimal("2.50")
    atr_low_multiple: Decimal = Decimal("0.60")
    adx_trend_threshold: Decimal = Decimal("20")
    ema_separation_trend_atr: Decimal = Decimal("0.35")
    min_history_m1: int = 60
    min_history_m5: int = 30
    signal_expiry_minutes: int = 15
    watchlist_setup_expiry_minutes: int = 30
    score_a: Decimal = Decimal("85")
    score_b: Decimal = Decimal("75")
    score_c: Decimal = Decimal("60")
    allowed_entry_modes: Tuple[BreakoutEntryMode, ...] = (
        BreakoutEntryMode.IMMEDIATE,
        BreakoutEntryMode.RETEST,
    )
    provisional: bool = True

    def __post_init__(self):
        if type(self.symbol) is not str or not self.symbol or self.symbol.strip() != self.symbol:
            raise ValueError("profile symbol must be a non-empty canonical identifier")
        strategies = tuple(self.enabled_strategies)
        if not strategies or any(not isinstance(item, StrategyType) for item in strategies):
            raise ValueError("enabled_strategies must be a non-empty StrategyType collection")
        if len(set(strategies)) != len(strategies):
            raise ValueError("duplicate enabled strategy")
        object.__setattr__(self, "enabled_strategies", strategies)
        modes = tuple(self.allowed_entry_modes)
        if not modes or any(not isinstance(item, BreakoutEntryMode) for item in modes):
            raise ValueError("allowed_entry_modes must be a non-empty BreakoutEntryMode collection")
        object.__setattr__(self, "allowed_entry_modes", modes)
        if self.vwap_policy not in VWAP_POLICIES:
            raise ValueError("unsupported vwap_policy")
        if self.volume_basis not in (VOLUME_BASIS_TRADED, VOLUME_BASIS_TICK):
            raise ValueError("volume_basis must name an explicit provider basis")
        for name in ("ema_fast_period", "ema_slow_period", "atr_period", "rsi_period", "adx_period",
                     "volume_window", "range_lookback", "structure_lookback", "retest_lookback",
                     "min_history_m1", "min_history_m5", "signal_expiry_minutes",
                     "watchlist_setup_expiry_minutes", "swing_lookback", "consolidation_min_age",
                     "vwap_rolling_bars"):
            _positive_int(getattr(self, name), name)
        if self.ema_fast_period >= self.ema_slow_period:
            raise ValueError("ema_fast_period must be below ema_slow_period")
        for name in ("min_relative_volume", "range_min_width_atr", "range_max_width_atr",
                     "range_tolerance_atr", "consolidation_max_width_atr", "breakout_buffer_atr",
                     "breakout_min_body_ratio", "breakout_min_close_location",
                     "breakout_max_opposing_wick_ratio", "max_entry_extension_atr",
                     "momentum_max_extension_atr", "max_candle_atr_multiple",
                     "max_breakout_candle_atr",
                     "pullback_zone_atr", "momentum_min_body_ratio", "momentum_min_close_location",
                     "momentum_max_opposing_wick_ratio", "retest_tolerance_atr", "stop_buffer_atr",
                     "min_stop_atr", "max_stop_atr", "min_reward_risk", "target_r_multiple",
                     "spread_limit_ticks", "atr_high_multiple", "atr_low_multiple",
                     "adx_trend_threshold", "ema_separation_trend_atr", "score_a", "score_b",
                     "score_c"):
            _decimal_in(getattr(self, name), name, ZERO, Decimal("100000"))
        if self.min_reward_risk < Decimal("2.0"):
            raise ValueError("min_reward_risk may be raised but never below the 1:2 minimum")
        if self.min_stop_atr >= self.max_stop_atr:
            raise ValueError("min_stop_atr must be below max_stop_atr")
        if self.range_min_width_atr >= self.range_max_width_atr:
            raise ValueError("range_min_width_atr must be below range_max_width_atr")
        if not (self.score_a > self.score_b > self.score_c):
            raise ValueError("quality thresholds must descend: A > B > C")
        _non_negative_int(self.range_min_touches, "range_min_touches")


@dataclass(frozen=True)
class ScoringWeights:
    """Transparent, versioned evidence weights. Provisional by construction."""

    structure: Decimal = Decimal("0.20")
    regime: Decimal = Decimal("0.20")
    entry: Decimal = Decimal("0.20")
    momentum: Decimal = Decimal("0.15")
    volume: Decimal = Decimal("0.10")
    volatility: Decimal = Decimal("0.10")
    reward_risk: Decimal = Decimal("0.05")

    def __post_init__(self):
        total = sum((weight for _, weight in self.items()), ZERO)
        if total != ONE:
            raise ValueError("scoring weights must sum to exactly 1.0")

    def items(self) -> Tuple[Tuple[str, Decimal], ...]:
        return (
            ("structure", self.structure),
            ("regime", self.regime),
            ("entry", self.entry),
            ("momentum", self.momentum),
            ("volume", self.volume),
            ("volatility", self.volatility),
            ("reward_risk", self.reward_risk),
        )


def _gold_profile() -> SymbolProfile:
    return SymbolProfile(
        symbol="XAUUSD",
        enabled_strategies=(
            StrategyType.TREND_CONTINUATION,
            StrategyType.MOMENTUM_CONTINUATION,
            StrategyType.BREAKOUT,
            StrategyType.BREAKOUT_RETEST,
            StrategyType.RANGE_REVERSAL,
        ),
        vwap_policy="UTC_CALENDAR_DAY",
        spread_limit_ticks=Decimal("40"),
        range_min_width_atr=Decimal("1.50"),
        range_max_width_atr=Decimal("6.00"),
    )


def _btc_profile() -> SymbolProfile:
    return SymbolProfile(
        symbol="BTCUSD",
        enabled_strategies=(
            StrategyType.TREND_CONTINUATION,
            StrategyType.MOMENTUM_CONTINUATION,
            StrategyType.BREAKOUT,
            StrategyType.BREAKOUT_RETEST,
            StrategyType.RANGE_REVERSAL,
        ),
        vwap_policy="ROLLING_24H",
        vwap_rolling_bars=480,
        spread_limit_ticks=Decimal("60"),
        range_min_width_atr=Decimal("1.80"),
        range_max_width_atr=Decimal("7.00"),
        max_entry_extension_atr=Decimal("1.40"),
    )


def _eth_profile() -> SymbolProfile:
    return SymbolProfile(
        symbol="ETHUSD",
        enabled_strategies=(
            StrategyType.TREND_CONTINUATION,
            StrategyType.MOMENTUM_CONTINUATION,
            StrategyType.BREAKOUT,
            StrategyType.BREAKOUT_RETEST,
            StrategyType.RANGE_REVERSAL,
        ),
        vwap_policy="ROLLING_24H",
        vwap_rolling_bars=480,
        spread_limit_ticks=Decimal("60"),
        range_min_width_atr=Decimal("1.80"),
        range_max_width_atr=Decimal("7.00"),
        max_entry_extension_atr=Decimal("1.40"),
    )


DEFAULT_PROFILES: Mapping[str, SymbolProfile] = MappingProxyType({
    "XAUUSD": _gold_profile(),
    "BTCUSD": _btc_profile(),
    "ETHUSD": _eth_profile(),
})


# Regime -> independently eligible strategies. A regime that is not listed here
# (HIGH_VOLATILITY, UNKNOWN) yields no eligible strategy by design.
REGIME_STRATEGY_ELIGIBILITY: Mapping[Regime, Tuple[StrategyType, ...]] = MappingProxyType({
    Regime.TREND_BULLISH: (
        StrategyType.TREND_CONTINUATION,
        StrategyType.MOMENTUM_CONTINUATION,
        StrategyType.BREAKOUT,
        StrategyType.BREAKOUT_RETEST,
    ),
    Regime.TREND_BEARISH: (
        StrategyType.TREND_CONTINUATION,
        StrategyType.MOMENTUM_CONTINUATION,
        StrategyType.BREAKOUT,
        StrategyType.BREAKOUT_RETEST,
    ),
    Regime.RANGE: (
        StrategyType.RANGE_REVERSAL,
        StrategyType.BREAKOUT,
        StrategyType.BREAKOUT_RETEST,
    ),
    Regime.BREAKOUT_SETUP: (
        StrategyType.BREAKOUT,
        StrategyType.BREAKOUT_RETEST,
    ),
    Regime.BREAKOUT_CONFIRMED: (
        StrategyType.BREAKOUT,
        StrategyType.BREAKOUT_RETEST,
        StrategyType.MOMENTUM_CONTINUATION,
    ),
    Regime.LOW_VOLATILITY: (
        StrategyType.BREAKOUT,
        StrategyType.RANGE_REVERSAL,
    ),
    Regime.TRANSITION: (
        StrategyType.BREAKOUT_RETEST,
        StrategyType.RANGE_REVERSAL,
    ),
    Regime.HIGH_VOLATILITY: (),
    Regime.UNKNOWN: (),
})


def strategies_for_regime(regime: Regime) -> Tuple[StrategyType, ...]:
    """Regime eligibility only. It never asserts that the setup exists."""
    if not isinstance(regime, Regime):
        raise ValueError("regime must be a Regime value")
    return REGIME_STRATEGY_ELIGIBILITY.get(regime, ())


@dataclass(frozen=True)
class StrategyConfig:
    """Global strategy behaviour. Profiles are immutable and per-instrument."""

    profiles: Mapping[str, SymbolProfile] = field(default_factory=lambda: dict(DEFAULT_PROFILES))
    weights: ScoringWeights = field(default_factory=ScoringWeights)
    max_concurrent_positions: int = MAX_CONCURRENT_POSITIONS
    max_candidates_per_symbol: int = 5
    strategy_version: str = STRATEGY_VERSION
    config_version: str = CONFIG_VERSION
    scoring_version: str = SCORING_VERSION
    require_completed_candles: bool = True
    watchlist_capacity: int = 32

    def __post_init__(self):
        profiles = dict(self.profiles)
        if not profiles:
            raise ValueError("at least one symbol profile is required")
        for symbol, profile in profiles.items():
            if not isinstance(profile, SymbolProfile):
                raise ValueError("profiles must map to SymbolProfile values")
            if profile.symbol != symbol:
                raise ValueError("profile symbol must match its mapping key")
        object.__setattr__(self, "profiles", MappingProxyType(profiles))
        if not isinstance(self.weights, ScoringWeights):
            raise ValueError("weights must be ScoringWeights")
        if self.max_concurrent_positions != MAX_CONCURRENT_POSITIONS:
            raise ValueError("strategy may not alter the protected concurrency limit")
        _positive_int(self.max_candidates_per_symbol, "max_candidates_per_symbol")
        _positive_int(self.watchlist_capacity, "watchlist_capacity")
        if type(self.require_completed_candles) is not bool or not self.require_completed_candles:
            raise ValueError("completed candles are mandatory")
        for name in ("strategy_version", "config_version", "scoring_version"):
            value = getattr(self, name)
            if type(value) is not str or not value or value.strip() != value:
                raise ValueError(f"{name} must be a non-empty identifier")

    def profile(self, symbol: str) -> SymbolProfile:
        try:
            return self.profiles[symbol]
        except KeyError as exc:
            raise ValueError(f"no strategy profile for symbol {symbol!r}") from exc

    @property
    def symbols(self) -> Tuple[str, ...]:
        return tuple(sorted(self.profiles))


def default_config() -> StrategyConfig:
    return StrategyConfig()
