"""Regression tests for the market-data builder's replay-clock contract."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.market_data.clock import ReplayClock, SystemClock
from app.market_data.models import MarketTick
from app.pipeline import build_market_data_engine

from .conftest import BASE_TIME, make_market_data_config


class _TickProvider:
    def __init__(self, ticks):
        self._ticks = tuple(ticks)

    def ticks(self):
        return self._ticks


def _tick(symbol: str, seconds: int, sequence: int) -> MarketTick:
    return MarketTick(
        symbol=symbol,
        bid=Decimal("100.0000"),
        ask=Decimal("100.0002"),
        source_timestamp=BASE_TIME + timedelta(seconds=seconds),
        source="REPLAY_CLOCK_TEST",
        source_sequence=sequence,
    )


def test_builder_advances_the_injected_replay_clock_monotonically():
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1), _tick("XAUUSD", 2, 2), _tick("XAUUSD", 5, 3)))

    engine = build_market_data_engine(make_market_data_config(), provider, clock)

    assert engine.clock is clock
    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    assert len(engine.accepted_ticks["XAUUSD"]) == 3


def test_builder_keeps_clock_unchanged_for_empty_provider():
    clock = ReplayClock(BASE_TIME)

    engine = build_market_data_engine(make_market_data_config(), _TickProvider(()), clock)

    assert engine.clock is clock
    assert clock.now() == BASE_TIME
    assert engine.accepted_ticks["XAUUSD"] == []


def test_builder_preserves_out_of_order_rejection_without_rewinding_clock():
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),
        _tick("XAUUSD", 2, 2),
        _tick("XAUUSD", 1, 3),
    ))

    engine = build_market_data_engine(make_market_data_config(), provider, clock)

    assert clock.now() == BASE_TIME + timedelta(seconds=2)
    assert len(engine.accepted_ticks["XAUUSD"]) == 2
    assert "OUT_OF_ORDER_TICK" in engine.rejection_reasons["XAUUSD"]


def test_builder_uses_one_replay_clock_across_multiple_symbols():
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),
        _tick("BTCUSD", 1, 1),
        _tick("XAUUSD", 3, 2),
        _tick("BTCUSD", 4, 2),
    ))

    engine = build_market_data_engine(
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, clock,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=4)
    assert len(engine.accepted_ticks["XAUUSD"]) == 2
    assert len(engine.accepted_ticks["BTCUSD"]) == 2


def test_builder_rejects_a_non_replay_clock():
    with pytest.raises(ValueError, match="ReplayClock"):
        build_market_data_engine(
            make_market_data_config(), _TickProvider(()), SystemClock(),
        )
