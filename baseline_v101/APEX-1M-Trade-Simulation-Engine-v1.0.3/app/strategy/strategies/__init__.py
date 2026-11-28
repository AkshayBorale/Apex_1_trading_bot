"""Independent strategy modules. Each one is evaluated in isolation."""
from ..enums import StrategyType
from .base import StrategyBase, StrategyDraft, StrategyEvaluation, draft_candidate
from .breakout import Breakout
from .breakout_retest import BreakoutRetest
from .momentum_continuation import MomentumContinuation
from .range_reversal import RangeReversal
from .trend_continuation import TrendContinuation

STRATEGY_REGISTRY = {
    StrategyType.TREND_CONTINUATION: TrendContinuation,
    StrategyType.MOMENTUM_CONTINUATION: MomentumContinuation,
    StrategyType.BREAKOUT: Breakout,
    StrategyType.BREAKOUT_RETEST: BreakoutRetest,
    StrategyType.RANGE_REVERSAL: RangeReversal,
}


def build_strategy(strategy_type: StrategyType) -> StrategyBase:
    try:
        return STRATEGY_REGISTRY[strategy_type]()
    except KeyError as exc:
        raise ValueError(f"unsupported strategy {strategy_type!r}") from exc


__all__ = [
    "Breakout", "BreakoutRetest", "MomentumContinuation", "RangeReversal",
    "STRATEGY_REGISTRY", "StrategyBase", "StrategyDraft", "StrategyEvaluation",
    "TrendContinuation", "build_strategy", "draft_candidate",
]
