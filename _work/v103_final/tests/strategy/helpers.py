"""Shared test helpers: profile overrides and engine construction."""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, Optional, Tuple

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig, SymbolProfile
from app.strategy.engine import StrategyEngine


def profile_for(symbol: str = "XAUUSD", **overrides: Any) -> SymbolProfile:
    return replace(DEFAULT_PROFILES[symbol], **overrides)


def engine_for(symbol: str = "XAUUSD", profile_overrides: Optional[Dict[str, Any]] = None,
               **config_kwargs: Any) -> Tuple[StrategyEngine, SymbolProfile]:
    chosen = profile_for(symbol, **(profile_overrides or {}))
    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = chosen
    return StrategyEngine(StrategyConfig(profiles=profiles, **config_kwargs)), chosen


def trace_for(result, strategy):
    matches = [item for item in result.traces if item.strategy is strategy]
    assert matches, f"no trace for {strategy}"
    return matches[0]


def selected_strategies(result):
    return [item.strategy for item in result.selected]
