"""Per-instrument isolation: config, metadata and price precision."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from tests.strategy.support import range_context, replay_frame, trend_context

D = Decimal
SYMBOLS = ("XAUUSD", "BTCUSD", "ETHUSD")


def engine_for(symbol="XAUUSD", **overrides):
    from tests.strategy.helpers import profile_for

    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = profile_for(symbol, **overrides)
    return StrategyEngine(StrategyConfig(profiles=profiles))


def test_each_instrument_is_scanned_independently():
    results = {}
    for symbol in SYMBOLS:
        ctx = trend_context(symbol)
        results[symbol] = engine_for(symbol).evaluate_context(ctx)
    for symbol, result in results.items():
        assert result.symbol == symbol
        assert result.selected and result.selected[0].symbol == symbol


def test_candidate_identity_includes_the_symbol():
    ids = {symbol: engine_for(symbol).evaluate_context(trend_context(symbol)).selected[0].candidate_id
           for symbol in SYMBOLS}
    assert len(set(ids.values())) == 3


def test_price_precision_follows_symbol_metadata():
    for symbol in SYMBOLS:
        ctx = trend_context(symbol)
        candidate = engine_for(symbol).evaluate_context(ctx).selected[0]
        tick = ctx.tick_size
        for price in (candidate.entry_reference, candidate.stop_loss, candidate.take_profit):
            assert (price / tick) == (price / tick).to_integral_value()


def test_configuration_is_isolated_per_symbol():
    assert DEFAULT_PROFILES["XAUUSD"].vwap_policy != DEFAULT_PROFILES["BTCUSD"].vwap_policy
    assert DEFAULT_PROFILES["BTCUSD"].spread_limit_ticks != DEFAULT_PROFILES["XAUUSD"].spread_limit_ticks


def test_headroom_profiles_do_not_leak_between_symbols():
    profiles = dict(DEFAULT_PROFILES)
    from tests.strategy.helpers import profile_for
    profiles["XAUUSD"] = profile_for("XAUUSD", min_reward_risk=Decimal("9"))
    engine = StrategyEngine(StrategyConfig(profiles=profiles))
    assert engine.config.profile("XAUUSD").min_reward_risk == Decimal("9")
    assert engine.config.profile("BTCUSD").min_reward_risk != Decimal("9")


def test_portfolio_selection_never_picks_two_positions():
    items = {}
    for symbol in SYMBOLS:
        frame = replay_frame(symbol)
        items[symbol] = (frame.snapshot, frame.m1, frame.m5)
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    result = engine.evaluate_market(items)
    assert len(result.selected) <= 1
    assert result.no_trade is False
    assert len(result.results) == 3


def test_unknown_symbol_is_rejected():
    ctx = range_context("XAUUSD")
    engine = StrategyEngine(StrategyConfig(profiles={"BTCUSD": DEFAULT_PROFILES["BTCUSD"]}))
    try:
        engine.evaluate_context(ctx)
    except ValueError as exc:
        assert "profile" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("missing profile must be rejected")
