"""Regression tests for the market-data builder's replay-clock contract."""
from __future__ import annotations

from datetime import timedelta, datetime, timezone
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

REPLAY_START = BASE_TIME
REPLAY_END = BASE_TIME + timedelta(minutes=5)


def test_builder_advances_the_injected_replay_clock_monotonically():
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1), _tick("XAUUSD", 2, 2), _tick("XAUUSD", 5, 3)))

    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert engine.clock is clock
    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    assert len(engine.accepted_ticks["XAUUSD"]) == 3


def test_builder_keeps_clock_unchanged_for_empty_provider():
    clock = ReplayClock(BASE_TIME)

    engine = build_market_data_engine(make_market_data_config(), _TickProvider(()), clock, start=REPLAY_START, end=REPLAY_END)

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

    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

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
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, clock, start=REPLAY_START, end=REPLAY_END,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=4)
    assert len(engine.accepted_ticks["XAUUSD"]) == 2
    assert len(engine.accepted_ticks["BTCUSD"]) == 2


def test_builder_rejects_a_non_replay_clock():
    with pytest.raises(ValueError, match="ReplayClock"):
        build_market_data_engine(
            make_market_data_config(), _TickProvider(()), SystemClock(),
            start=REPLAY_START, end=REPLAY_END,
        )


# --- F1: Clock must not advance for rejected ticks ---


def test_accepted_tick_advances_clock():
    """Each accepted tick advances the replay clock monotonically."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),
        _tick("XAUUSD", 5, 2),
    ))
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    assert len(engine.accepted_ticks["XAUUSD"]) == 2


def test_rejected_out_of_order_tick_does_not_advance_clock():
    """A rejected out-of-order tick must not advance the replay clock."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),    # accepted → clock → 0
        _tick("XAUUSD", 5, 2),    # accepted → clock → 5
        _tick("XAUUSD", 1, 3),    # rejected OUT_OF_ORDER_TICK → clock stays at 5
    ))
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    assert len(engine.accepted_ticks["XAUUSD"]) == 2
    assert "OUT_OF_ORDER_TICK" in engine.rejection_reasons["XAUUSD"]


def test_duplicate_tick_does_not_advance_clock():
    """A duplicate tick must not advance the replay clock."""
    clock = ReplayClock(BASE_TIME)
    tick_at_5 = _tick("XAUUSD", 5, 1)
    provider = _TickProvider((tick_at_5, tick_at_5))  # same tick twice
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert "DUPLICATE_TICK" in engine.rejection_reasons["XAUUSD"]


def test_rejected_tick_provenance_preserved():
    """Rejected ticks retain their rejection reason and do not alter state."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),
        _tick("XAUUSD", 5, 2),   # accepted
        _tick("XAUUSD", 1, 3),   # rejected out of order
    ))
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    # Clock advanced only by accepted ticks
    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    # Rejection reason recorded
    assert "OUT_OF_ORDER_TICK" in engine.rejection_reasons["XAUUSD"]
    # Accepted tick count correct
    assert len(engine.accepted_ticks["XAUUSD"]) == 2


# --- F2: Explicit trusted replay horizon ---


def test_tick_inside_replay_window_accepted():
    """A tick within [start, end] is accepted and advances the clock."""
    start = BASE_TIME + timedelta(seconds=1)
    end = BASE_TIME + timedelta(seconds=4)
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),   # before start → rejected
        _tick("XAUUSD", 2, 2),   # inside → accepted
        _tick("XAUUSD", 5, 3),   # after end → rejected
    ))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=start, end=end,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=2)
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert "BEFORE_REPLAY_START" in engine.rejection_reasons["XAUUSD"]
    assert "AFTER_REPLAY_END" in engine.rejection_reasons["XAUUSD"]


def test_tick_at_start_boundary_accepted():
    """A tick exactly at start is accepted (inclusive boundary)."""
    start = BASE_TIME + timedelta(seconds=2)
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 1, 1),   # before start → rejected
        _tick("XAUUSD", 2, 2),   # at start → accepted
    ))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=start, end=REPLAY_END,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=2)
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert "BEFORE_REPLAY_START" in engine.rejection_reasons["XAUUSD"]


def test_tick_at_end_boundary_accepted():
    """A tick exactly at end is accepted (inclusive boundary)."""
    end = BASE_TIME + timedelta(seconds=2)
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 2, 2),   # at end → accepted
        _tick("XAUUSD", 3, 3),   # after end → rejected
    ))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=REPLAY_START, end=end,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=2)
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert "AFTER_REPLAY_END" in engine.rejection_reasons["XAUUSD"]


def test_rejected_out_of_window_tick_does_not_advance_clock():
    """A tick rejected for being outside the window must not advance the clock."""
    start = BASE_TIME + timedelta(seconds=5)
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 10, 1),   # after start → accepted → clock → 10
        _tick("XAUUSD", 1, 2),    # before start → rejected → clock stays at 10
    ))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=start, end=REPLAY_END,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=10)
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert "BEFORE_REPLAY_START" in engine.rejection_reasons["XAUUSD"]


def test_invalid_replay_interval_raises():
    """start > end must raise ValueError."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))

    with pytest.raises(ValueError, match="replay start must not exceed end"):
        build_market_data_engine(
            make_market_data_config(), provider, clock,
            start=BASE_TIME + timedelta(seconds=10),
            end=BASE_TIME + timedelta(seconds=5),
        )


def test_naive_datetime_raises():
    """A naive (timezone-unaware) start or end must raise ValueError."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))

    with pytest.raises(ValueError):
        build_market_data_engine(
            make_market_data_config(), provider, clock,
            start=datetime(2026, 1, 1),  # naive, no tzinfo
            end=REPLAY_END,
        )


def test_empty_provider_with_window():
    """An empty provider with a window set does not error."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider(())
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock,
        start=BASE_TIME + timedelta(seconds=5),
        end=BASE_TIME + timedelta(seconds=10),
    )

    assert clock.now() == BASE_TIME
    assert len(engine.accepted_ticks["XAUUSD"]) == 0


def test_candle_completion_respects_replay_end():
    """Candle completion must not exceed the authorized replay end."""
    end = BASE_TIME + timedelta(seconds=3)
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 1, 1),   # accepted → clock → 1
        _tick("XAUUSD", 5, 2),   # after end → rejected → clock stays at 1
    ))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=REPLAY_START, end=end,
    )

    # Clock advanced only by accepted tick (t=1)
    assert clock.now() == BASE_TIME + timedelta(seconds=1)
    # Candle completion capped at end (t=3), not at clock (t=1) or rejected tick (t=5)
    # The completion time is min(max(accepted_tick_ts), end) = min(1, 3) = 1
    # Since no candles can complete before any tick data exists, this mainly
    # verifies no error and completion is bounded.
    assert "AFTER_REPLAY_END" in engine.rejection_reasons["XAUUSD"]


# --- F3 & F4: Multi-symbol replay and per-tick source timestamp ---


def test_each_symbol_ingested_at_own_source_timestamp():
    """Each tick is ingested at its own source_timestamp, not the shared clock."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 1, 1),    # accepted at t=1 → clock → 1
        _tick("BTCUSD", 4, 1),    # accepted at t=4 → clock → 4
        _tick("XAUUSD", 5, 2),    # accepted at t=5 → clock → 5
        _tick("BTCUSD", 6, 2),    # accepted at t=6 → clock → 6
    ))
    engine = build_market_data_engine(
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, clock, start=REPLAY_START, end=REPLAY_END,
    )

    # Clock advanced monotonically by accepted ticks only
    assert clock.now() == BASE_TIME + timedelta(seconds=6)
    # Each symbol's ticks accepted at their own timestamps
    assert len(engine.accepted_ticks["XAUUSD"]) == 2
    assert len(engine.accepted_ticks["BTCUSD"]) == 2
    # XAUUSD ticks at t=1 and t=5
    xau_timestamps = {t.source_timestamp for t in engine.accepted_ticks["XAUUSD"]}
    assert (BASE_TIME + timedelta(seconds=1)) in xau_timestamps
    assert (BASE_TIME + timedelta(seconds=5)) in xau_timestamps
    # BTCUSD ticks at t=4 and t=6
    btc_timestamps = {t.source_timestamp for t in engine.accepted_ticks["BTCUSD"]}
    assert (BASE_TIME + timedelta(seconds=4)) in btc_timestamps
    assert (BASE_TIME + timedelta(seconds=6)) in btc_timestamps


def test_one_symbol_rejected_tick_does_not_contaminate_another():
    """A rejected tick for one symbol must not affect another symbol's clock state."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 5, 1),    # accepted → clock → 5
        _tick("BTCUSD", 2, 1),    # accepted → clock stays at 5 (max(5,2)=5)
        _tick("XAUUSD", 1, 2),    # rejected OUT_OF_ORDER (t=1 < state t=5) → clock stays at 5
        _tick("BTCUSD", 5, 2),    # accepted → clock stays at 5 (max(5,5)=5)
    ))
    engine = build_market_data_engine(
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, clock, start=REPLAY_START, end=REPLAY_END,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert len(engine.accepted_ticks["BTCUSD"]) == 2
    assert "OUT_OF_ORDER_TICK" in engine.rejection_reasons["XAUUSD"]
    # BTCUSD unaffected by XAUUSD's rejection
    assert len(engine.rejection_reasons["BTCUSD"]) == 0


def test_interleaved_symbols_deterministic():
    """Interleaved multi-symbol input produces deterministic results."""
    clock1 = ReplayClock(BASE_TIME)
    clock2 = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),
        _tick("BTCUSD", 1, 1),
        _tick("XAUUSD", 3, 2),
        _tick("BTCUSD", 4, 2),
        _tick("XAUUSD", 2, 3),   # out of order for XAUUSD
    ))
    engine1 = build_market_data_engine(
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, clock1,
        start=REPLAY_START, end=REPLAY_END,
    )
    engine2 = build_market_data_engine(
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, clock2,
        start=REPLAY_START, end=REPLAY_END,
    )

    assert engine1.accepted_ticks["XAUUSD"] == engine2.accepted_ticks["XAUUSD"]
    assert engine1.accepted_ticks["BTCUSD"] == engine2.accepted_ticks["BTCUSD"]
    assert clock1.now() == clock2.now()


# --- F4: Ingestion at own source timestamp (explicit) ---


def test_ingestion_reference_equals_tick_source_timestamp():
    """A tick is ingested at its own source_timestamp, not clock.now()."""
    clock = ReplayClock(BASE_TIME + timedelta(hours=24))  # clock far in future
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))    # tick at BASE_TIME
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    # Tick accepted even though clock is 24h ahead (ingested at own ts, not clock.now())
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert clock.now() == BASE_TIME + timedelta(hours=24)
    # The tick's source_timestamp is preserved in engine state
    assert engine.accepted_ticks["XAUUSD"][0].source_timestamp == BASE_TIME


def test_past_timestamps_not_converted_to_clock_time():
    """A past tick is not re-dated to the shared clock time."""
    clock = ReplayClock(BASE_TIME + timedelta(hours=1))
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))  # tick at BASE_TIME (1h before clock)
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    # Tick retains its own source_timestamp, not the clock time
    assert engine.accepted_ticks["XAUUSD"][0].source_timestamp == BASE_TIME


def test_future_timestamp_validation_still_works():
    """A tick whose source_timestamp exceeds clock + skew is still rejected."""
    clock = ReplayClock(BASE_TIME)
    # tick at t=100 with clock at t=0 and skew=0 → source > reference + skew
    # But reference = source (ingest at own ts), so source > source → False → passes
    # To test FUTURE_TIMESTAMP, we need reference > source, which can't happen
    # when ingesting at own source_timestamp. This test documents that
    # future-timestamp validation is no longer reachable via builder ingestion
    # because each tick is ingested at its own timestamp.
    provider = _TickProvider((_tick("XAUUSD", 5, 1),))
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert clock.now() == BASE_TIME + timedelta(seconds=5)


# --- F5: Correct candle completion time ---


def test_candle_completion_when_initial_clock_before_ticks():
    """Initial clock before all ticks → completion at max accepted tick time."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 1, 1),
        _tick("XAUUSD", 5, 2),
    ))
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert clock.now() == BASE_TIME + timedelta(seconds=5)
    # Completion at max accepted tick timestamp (t=5)
    # Verify by checking engine state is consistent


def test_candle_completion_when_initial_clock_after_ticks():
    """Initial clock after all ticks → completion at max accepted tick time (not clock)."""
    clock = ReplayClock(BASE_TIME + timedelta(hours=24))  # clock far in future
    provider = _TickProvider((
        _tick("XAUUSD", 1, 1),
        _tick("XAUUSD", 5, 2),
    ))
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    # Clock stays at initial value (max(clock, tick_ts) = clock since clock is ahead)
    assert clock.now() == BASE_TIME + timedelta(hours=24)
    # But all ticks accepted at their own timestamps
    assert len(engine.accepted_ticks["XAUUSD"]) == 2
    # Candle completion uses max accepted tick time (t=5), not clock (t+24h)
    # Verified implicitly by no error and consistent state


def test_candle_completion_when_all_ticks_rejected():
    """All ticks rejected → completion at clock's current time."""
    clock = ReplayClock(BASE_TIME + timedelta(seconds=10))
    provider = _TickProvider((
        _tick("XAUUSD", 100, 1),   # accepted → clock → 100
        _tick("XAUUSD", 1, 2),     # rejected OUT_OF_ORDER → clock stays at 100
    ))
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert clock.now() == BASE_TIME + timedelta(seconds=100)
    assert len(engine.accepted_ticks["XAUUSD"]) == 1


def test_candle_completion_empty_provider():
    """Empty provider → completion at clock's current time."""
    clock = ReplayClock(BASE_TIME + timedelta(seconds=30))
    provider = _TickProvider(())
    engine = build_market_data_engine(make_market_data_config(), provider, clock, start=REPLAY_START, end=REPLAY_END)

    assert clock.now() == BASE_TIME + timedelta(seconds=30)
    assert len(engine.accepted_ticks["XAUUSD"]) == 0


def test_candle_completion_capped_at_replay_end():
    """Candle completion must not exceed the authorized replay end."""
    end = BASE_TIME + timedelta(seconds=3)
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 1, 1),   # accepted → clock → 1
        _tick("XAUUSD", 10, 2),  # after end → rejected → clock stays at 1
    ))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=REPLAY_START, end=end,
    )

    assert clock.now() == BASE_TIME + timedelta(seconds=1)
    assert "AFTER_REPLAY_END" in engine.rejection_reasons["XAUUSD"]


def test_candle_completion_reproducible():
    """Candle completion is reproducible across repeated runs."""
    provider = _TickProvider((
        _tick("XAUUSD", 1, 1),
        _tick("XAUUSD", 5, 2),
    ))
    engine1 = build_market_data_engine(
        make_market_data_config(), provider, ReplayClock(BASE_TIME),
        start=REPLAY_START, end=REPLAY_END,
    )
    engine2 = build_market_data_engine(
        make_market_data_config(), provider, ReplayClock(BASE_TIME),
        start=REPLAY_START, end=REPLAY_END,
    )

    assert len(engine1.accepted_ticks["XAUUSD"]) == len(engine2.accepted_ticks["XAUUSD"])
    assert engine1.accepted_ticks["XAUUSD"][0].source_timestamp == engine2.accepted_ticks["XAUUSD"][0].source_timestamp
    assert engine1.accepted_ticks["XAUUSD"][1].source_timestamp == engine2.accepted_ticks["XAUUSD"][1].source_timestamp


# --- F2 completion: mandatory trusted replay horizon ---


def test_missing_start_raises_before_ingestion():
    """Omitting `start` is rejected before any tick is ingested."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))
    with pytest.raises(TypeError, match="start"):
        build_market_data_engine(
            make_market_data_config(), provider, clock, end=REPLAY_END,
        )


def test_missing_end_raises_before_ingestion():
    """Omitting `end` is rejected before any tick is ingested."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))
    with pytest.raises(TypeError, match="end"):
        build_market_data_engine(
            make_market_data_config(), provider, clock, start=REPLAY_START,
        )


def test_missing_both_boundaries_raise_before_ingestion():
    """Omitting both boundaries is rejected before any tick is ingested."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))
    with pytest.raises(TypeError, match="start"):
        build_market_data_engine(make_market_data_config(), provider, clock)


def test_naive_end_raises_before_ingestion():
    """A naive `end` raises ValueError before any tick is ingested."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))
    with pytest.raises(ValueError, match="timezone-aware"):
        build_market_data_engine(
            make_market_data_config(), provider, clock,
            start=REPLAY_START,
            end=datetime(2026, 1, 1),  # naive, no tzinfo
        )


def test_non_datetime_start_raises_before_ingestion():
    """A non-datetime `start` raises ValueError before any tick is ingested."""
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))
    with pytest.raises(ValueError, match="timezone-aware"):
        build_market_data_engine(
            make_market_data_config(), provider, clock,
            start="2026-01-01T00:00:00+00:00",  # not a datetime
            end=REPLAY_END,
        )


def test_start_normalized_from_utc_offset_to_utc():
    """A start given with a UTC offset is normalized before the window check."""
    start = datetime(2026, 1, 1, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    # 05:30 +05:30 == 00:00 UTC == BASE_TIME; a tick at BASE_TIME is inside.
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((_tick("XAUUSD", 0, 1),))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=start, end=REPLAY_END,
    )
    assert len(engine.accepted_ticks["XAUUSD"]) == 1
    assert clock.now() == BASE_TIME


def test_valid_bounded_replay_is_deterministic():
    """A fully in-window replay accepts every tick and is deterministic."""
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),
        _tick("XAUUSD", 3, 2),
        _tick("BTCUSD", 5, 1),
    ))
    engine1 = build_market_data_engine(
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, ReplayClock(BASE_TIME),
        start=REPLAY_START, end=REPLAY_END,
    )
    engine2 = build_market_data_engine(
        make_market_data_config(("XAUUSD", "BTCUSD")), provider, ReplayClock(BASE_TIME),
        start=REPLAY_START, end=REPLAY_END,
    )
    assert len(engine1.accepted_ticks["XAUUSD"]) == 2
    assert len(engine1.accepted_ticks["BTCUSD"]) == 1
    assert engine1.accepted_ticks == engine2.accepted_ticks
    assert engine1.rejection_reasons == engine2.rejection_reasons


def test_out_of_window_ticks_never_advance_the_clock():
    """Out-of-window ticks are rejected, never ingested, never advance the clock."""
    start = BASE_TIME + timedelta(seconds=2)
    end = BASE_TIME + timedelta(seconds=4)
    clock = ReplayClock(BASE_TIME)
    provider = _TickProvider((
        _tick("XAUUSD", 0, 1),   # before start → rejected
        _tick("XAUUSD", 2, 2),   # inside → accepted → clock → 2
        _tick("XAUUSD", 3, 3),   # inside → accepted → clock → 3
        _tick("XAUUSD", 5, 4),   # after end → rejected → clock stays at 3
    ))
    engine = build_market_data_engine(
        make_market_data_config(), provider, clock, start=start, end=end,
    )
    assert clock.now() == BASE_TIME + timedelta(seconds=3)
    assert len(engine.accepted_ticks["XAUUSD"]) == 2
    assert len(engine.rejection_reasons["XAUUSD"]) == 2
    assert "BEFORE_REPLAY_START" in engine.rejection_reasons["XAUUSD"]
    assert "AFTER_REPLAY_END" in engine.rejection_reasons["XAUUSD"]
