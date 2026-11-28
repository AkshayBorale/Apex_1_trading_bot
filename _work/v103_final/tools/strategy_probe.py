"""Developer probe: print regime and every strategy decision for one fixture.

Not part of the shipped engine API; used to keep synthetic fixtures honest.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.strategy import StrategyEngine  # noqa: E402
from app.strategy.diagnostics import format_trace  # noqa: E402
from app.strategy.strategies import build_strategy  # noqa: E402
from tests.strategy.support import (  # noqa: E402
    breakout_context,
    retest_context,
    range_context,
    trend_context,
)
from app.strategy.config import strategies_for_regime  # noqa: E402


def probe(name, ctx):
    engine = StrategyEngine()
    result = engine.evaluate_context(ctx, select_portfolio=True)
    print("=" * 78)
    print(name, ctx.symbol)
    print("regime:", result.regime.regime.value, "confidence", result.regime.confidence,
          "volatility", result.regime.volatility.classification.value)
    print("trend:", result.regime.trend.direction, result.regime.trend.strength,
          "range valid", result.regime.range_state.valid,
          "width_atr", result.regime.range_state.width_atr,
          "compressed", result.regime.range_state.compressed)
    print("breakout:", result.regime.breakout.state, result.regime.breakout.direction)
    print("eligible:", [s.value for s in strategies_for_regime(result.regime.regime)])
    m5 = ctx.m5_indicators
    print("m5 atr", m5.atr, "ema", m5.ema_fast, m5.ema_slow, "adx", m5.adx,
          "rsi", m5.rsi, "structure", m5.structure.trend if m5.structure else None,
          "swingsH", m5.structure.swing_highs if m5.structure else None)
    print("m1 last", ctx.m1_last.close, "metrics", ctx.m1_indicators.last_candle)
    for st in strategies_for_regime(result.regime.regime):
        evaluation = build_strategy(st).evaluate(ctx)
        print("-", st.value, "produced" if evaluation.produced else "no draft",
              [r.value for r in evaluation.rejection_reasons])
        if not evaluation.produced:
            print("   failed:", evaluation.failed_mandatory)
    print("selected:", [(c.strategy.value, c.direction.value, c.quality_grade.value,
                         str(c.quality_score), str(c.net_reward_risk_ratio)) for c in result.selected])
    print("qualified:", len(result.qualified), "no_trade", result.no_trade)
    if result.no_trade:
        print("reasons:", [r.value for r in result.no_trade_reasons])


if __name__ == "__main__":
    probe("bull trend", trend_context("XAUUSD", "BULLISH"))
    probe("bear trend", trend_context("XAUUSD", "BEARISH"))
    probe("range", range_context("XAUUSD"))
    probe("breakout", breakout_context("XAUUSD", "BUY"))
    probe("breakout sell", breakout_context("XAUUSD", "SELL"))
    probe("retest", retest_context("XAUUSD"))
