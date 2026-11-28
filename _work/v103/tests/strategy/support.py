"""Deterministic synthetic fixtures for the Strategy Engine tests.

Everything here is offline: no file, network, database or broker access. Prices
are Decimals on the broker tick grid, timestamps are explicit UTC instants.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, Sequence, Tuple

from app.market_data.models import (
    CandleStatus,
    DataQuality,
    MarketCandle,
    MarketMode,
    MarketSnapshot,
    MarketTick,
    QualityState,
    SpreadMetrics,
    SymbolMetadata,
)
from app.strategy.config import DEFAULT_PROFILES, SymbolProfile
from app.strategy.market_adapter import build_context
from app.strategy.models import MarketSeries, StrategyContext
from app.strategy.replay import ReplayFrame

UTC = timezone.utc
SOURCE = "SYNTHETIC_FIXTURE"
DEFAULT_END = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)

_SPECS = {
    "XAUUSD": dict(tick_size=Decimal("0.01"), digits=2, base="XAU", contract=Decimal("100"),
                   base_price=Decimal("2000")),
    "BTCUSD": dict(tick_size=Decimal("0.01"), digits=2, base="BTC", contract=Decimal("1"),
                   base_price=Decimal("60000")),
    "ETHUSD": dict(tick_size=Decimal("0.01"), digits=2, base="ETH", contract=Decimal("1"),
                   base_price=Decimal("3000")),
}


def base_price(symbol: str) -> Decimal:
    return _SPECS[symbol]["base_price"]


def metadata(symbol: str, version: str = "1",
             effective: Optional[datetime] = None) -> SymbolMetadata:
    spec = _SPECS[symbol]
    return SymbolMetadata(
        broker_symbol=symbol,
        canonical_symbol=symbol,
        base_currency=spec["base"],
        quote_currency="USD",
        profit_currency="USD",
        contract_size=spec["contract"],
        tick_size=spec["tick_size"],
        tick_value=spec["tick_size"] * spec["contract"],
        digits=spec["digits"],
        volume_min=Decimal("0.01"),
        volume_max=Decimal("50"),
        volume_step=Decimal("0.01"),
        calculation_mode="FOREX",
        trading_status="FULL",
        source=SOURCE,
        effective_timestamp=effective or datetime(2025, 1, 1, tzinfo=UTC),
        account_currency="USD",
        version=version,
    )


def candle(symbol: str, timeframe: str, start: datetime, open_: Decimal, high: Decimal,
           low: Decimal, close: Decimal,
           volume: Optional[Decimal] = Decimal("100")) -> MarketCandle:
    minutes = 1 if timeframe == "M1" else 5
    return MarketCandle(
        symbol=symbol, timeframe=timeframe, open=open_, high=high, low=low, close=close,
        start_time=start, end_time=start + timedelta(minutes=minutes), source=SOURCE,
        status=CandleStatus.COMPLETE, volume=volume, price_basis="MID",
        source_provenance=(SOURCE,),
    )


def candles_from_closes(symbol: str, timeframe: str, closes: Sequence[Decimal],
                        end_time: datetime, wick: Decimal = Decimal("0.05"),
                        volume: Optional[Decimal] = Decimal("100")) -> Tuple[MarketCandle, ...]:
    """Open is the midpoint of the previous and current close, so bodies are real
    while highs and lows track the closes (needed for swing detection)."""
    minutes = 1 if timeframe == "M1" else 5
    closes = [Decimal(value) for value in closes]
    if not closes:
        return ()
    start = end_time - timedelta(minutes=len(closes) * minutes)
    output = []
    previous = closes[0]
    for index, close in enumerate(closes):
        open_ = previous if index == 0 else (previous + close) / Decimal(2)
        high = max(open_, close) + wick
        low = min(open_, close) - wick
        output.append(candle(symbol, timeframe, start + timedelta(minutes=index * minutes),
                             open_.quantize(Decimal("0.01")), high.quantize(Decimal("0.01")),
                             low.quantize(Decimal("0.01")), close.quantize(Decimal("0.01")),
                             volume))
        previous = close
    return tuple(output)


def mirror_candles(candles: Sequence[MarketCandle], axis: Decimal) -> Tuple[MarketCandle, ...]:
    """Reflect prices around ``axis`` (high/low swap), preserving timestamps."""
    output = []
    for item in candles:
        output.append(MarketCandle(
            symbol=item.symbol, timeframe=item.timeframe,
            open=axis * 2 - item.open, high=axis * 2 - item.low,
            low=axis * 2 - item.high, close=axis * 2 - item.close,
            start_time=item.start_time, end_time=item.end_time, source=item.source,
            status=item.status, volume=item.volume, price_basis=item.price_basis,
            source_provenance=item.source_provenance,
        ))
    return tuple(output)


def zigzag_trend(start_price: Decimal, count: int, step: Decimal,
                 amplitude: Decimal) -> List[Decimal]:
    closes = []
    price = Decimal(start_price)
    for index in range(count):
        offset = amplitude if index % 4 in (2, 3) else -amplitude
        closes.append((price + offset).quantize(Decimal("0.01")))
        price += step
    return closes


def oscillation(center: Decimal, count: int, amplitude: Decimal,
                period: int = 10) -> List[Decimal]:
    """Triangular oscillation between ``center - amplitude`` and ``center + amplitude``."""
    half = period // 2
    closes = []
    for index in range(count):
        phase = index % period
        fraction = (Decimal(phase) / Decimal(half) if phase <= half
                    else Decimal(period - phase) / Decimal(half))
        closes.append((Decimal(center) - amplitude + amplitude * Decimal(2) * fraction)
                      .quantize(Decimal("0.01")))
    return closes


def interpolate_m1(m5: Sequence[Decimal], bars_per_m5: int = 5,
                   groups: int = 13) -> List[Decimal]:
    window = list(m5[-(groups + 1):])
    m1: List[Decimal] = []
    for index in range(1, len(window)):
        previous = window[index - 1]
        target = window[index]
        for step in range(1, bars_per_m5 + 1):
            value = previous + (target - previous) * Decimal(step) / Decimal(bars_per_m5)
            m1.append(value.quantize(Decimal("0.01")))
    return m1


def make_snapshot(symbol: str, evaluation_time: datetime, m1: MarketCandle, m5: MarketCandle,
                  spread: Decimal = Decimal("0.20"),
                  meta: Optional[SymbolMetadata] = None,
                  degraded: bool = False) -> MarketSnapshot:
    meta = meta or metadata(symbol)
    bid = m1.close
    ask = bid + spread
    tick = MarketTick(symbol, bid, ask, evaluation_time, SOURCE, None, evaluation_time,
                      meta.version)
    point = Decimal(1).scaleb(-meta.digits)
    ticks = spread / meta.tick_size
    state = ("SPREAD_REJECTED" if ticks >= Decimal("100")
             else "SPREAD_WARNING" if ticks >= Decimal("10") else "SPREAD_NORMAL")
    spread_metrics = SpreadMetrics(spread, ticks, spread / point, state, meta.quote_currency)
    if degraded:
        quality = DataQuality(symbol, QualityState.DEGRADED, ("REJECTED_RECORDS",),
                              (("rejected", 1),))
        rejections = (("rejected", 1),)
    else:
        quality = DataQuality(symbol, QualityState.HEALTHY, (), ())
        rejections = ()
    return MarketSnapshot(
        symbol=symbol, tick=tick, m1=m1, m5=m5, metadata=meta, quality=quality,
        source=SOURCE, snapshot_timestamp=evaluation_time,
        last_successful_update=evaluation_time, rejections=rejections, gaps=(),
        spread=spread_metrics, mode=MarketMode.REPLAY, source_provenance=(SOURCE,),
        metadata_version=meta.version, observation_metadata_version=meta.version,
        require_m5=True,
    )


def context_from_candle_tuples(symbol: str, m1: Sequence[MarketCandle],
                               m5: Sequence[MarketCandle], end_time: datetime,
                               spread: Decimal = Decimal("0.20"),
                               profile: Optional[SymbolProfile] = None,
                               degraded: bool = False) -> StrategyContext:
    profile = profile or DEFAULT_PROFILES[symbol]
    meta = metadata(symbol)
    snapshot = make_snapshot(symbol, end_time, m1[-1], m5[-1], spread, meta, degraded)
    return build_context(snapshot, MarketSeries(symbol, "M1", tuple(m1), end_time),
                         MarketSeries(symbol, "M5", tuple(m5), end_time), profile)


def make_context(symbol: str, m1_closes: Sequence[Decimal], m5_closes: Sequence[Decimal],
                 end_time: Optional[datetime] = None, spread: Decimal = Decimal("0.20"),
                 m1_wick: Decimal = Decimal("0.05"), m5_wick: Decimal = Decimal("0.05"),
                 volume: Optional[Decimal] = Decimal("100"),
                 profile: Optional[SymbolProfile] = None,
                 final_m1: Optional[Tuple[Decimal, Decimal, Decimal, Decimal]] = None,
                 final_volume: Optional[Decimal] = None,
                 degraded: bool = False) -> StrategyContext:
    end_time = end_time or DEFAULT_END
    m1 = candles_from_closes(symbol, "M1", m1_closes, end_time, m1_wick, volume)
    if final_m1 is not None:
        open_, high, low, close = (Decimal(value).quantize(Decimal("0.01"))
                                   for value in final_m1)
        m1 = m1[:-1] + (candle(symbol, "M1", m1[-1].start_time, open_, high, low, close,
                               final_volume if final_volume is not None else volume),)
    m5 = candles_from_closes(symbol, "M5", m5_closes, end_time, m5_wick, volume)
    return context_from_candle_tuples(symbol, m1, m5, end_time, spread, profile, degraded)


def trend_context(symbol: str = "XAUUSD", direction: str = "BULLISH", pullback: bool = True,
                  end_time: Optional[datetime] = None,
                  step: Decimal = Decimal("0.12"), amplitude: Decimal = Decimal("0.90"),
                  m5_wick: Decimal = Decimal("0.70"),
                  spread: Decimal = Decimal("0.20"),
                  volume: Optional[Decimal] = Decimal("100"),
                  degraded: bool = False,
                  profile: Optional[SymbolProfile] = None) -> StrategyContext:
    base = base_price(symbol)
    m5 = zigzag_trend(base, 80, step, amplitude)
    m1 = interpolate_m1(m5, 5)
    if pullback:
        anchor = m5[-6]
        m1[-4:] = [m5[-1], anchor + step * Decimal("2"), anchor - step * Decimal("2"),
                   m5[-1] + step * Decimal("3")]
    if direction == "BEARISH":
        m5 = [(Decimal(2) * base - value).quantize(Decimal("0.01")) for value in m5]
        m1 = [(Decimal(2) * base - value).quantize(Decimal("0.01")) for value in m1]
    return make_context(symbol, m1, m5, end_time, spread=spread, m5_wick=m5_wick,
                        volume=volume, profile=profile, degraded=degraded)


def range_context(symbol: str = "XAUUSD", end_time: Optional[datetime] = None,
                  direction: str = "BUY", half_width: Decimal = Decimal("2.80"),
                  m5_wick: Decimal = Decimal("0.30"),
                  spread: Decimal = Decimal("0.20"),
                  volume_spike: Decimal = Decimal("200"),
                  broken: bool = False,
                  profile: Optional[SymbolProfile] = None) -> StrategyContext:
    base = base_price(symbol)
    center = base
    low, high = center - half_width, center + half_width
    m5 = oscillation(center, 80, half_width, period=10)
    m1 = oscillation(center, 69, half_width * Decimal("0.9"), period=12)
    if broken:
        # A completed close through the lower boundary: the range is gone.
        final = (low + Decimal("0.70"), low + Decimal("0.90"), low - Decimal("1.40"),
                 low - Decimal("1.20"))
    else:
        final = (low + Decimal("0.70"), low + Decimal("1.20"), low + Decimal("0.02"),
                 low + Decimal("1.00"))
    end = end_time or DEFAULT_END
    base_end = end - timedelta(minutes=1)
    m1_candles = candles_from_closes(symbol, "M1", m1, base_end,
                                     Decimal("0.05"), Decimal("100"))
    open_, hi, lo, close = final
    m1_candles = m1_candles + (candle(symbol, "M1", base_end, open_, hi, lo, close,
                                      volume_spike),)
    m5_candles = candles_from_closes(symbol, "M5", m5, end, m5_wick, Decimal("100"))
    if direction == "SELL":
        m1_candles = mirror_candles(m1_candles, center)
        m5_candles = mirror_candles(m5_candles, center)
    return context_from_candle_tuples(symbol, m1_candles, m5_candles, end, spread, profile)


def breakout_context(symbol: str = "XAUUSD", direction: str = "BUY",
                     end_time: Optional[datetime] = None, trigger: bool = True,
                     m5_wick: Decimal = Decimal("0.50"),
                     spread: Decimal = Decimal("0.20"),
                     profile: Optional[SymbolProfile] = None) -> StrategyContext:
    base = base_price(symbol)
    center = base + Decimal("0.80")
    amplitude = Decimal("0.80")
    m5 = oscillation(center, 80, amplitude, period=8)
    m1 = oscillation(center, 60, amplitude * Decimal("0.7"), period=10)
    upper = center + amplitude
    lower = center - amplitude
    end = end_time or DEFAULT_END
    m1_candles = candles_from_closes(symbol, "M1", m1, end - timedelta(minutes=1),
                                     Decimal("0.05"), Decimal("100"))
    if trigger:
        shaped = (upper + Decimal("0.20"), upper + Decimal("1.45"), upper - Decimal("0.45"),
                  upper + Decimal("1.25"))
        volume = Decimal("220")
    else:
        # Wick beyond the boundary (measured on M5, hence the extra wick) but
        # closes back inside the range: a false breakout.
        shaped = (upper - Decimal("0.20"), upper + Decimal("0.90"), upper - Decimal("0.30"),
                  upper - Decimal("0.10"))
        volume = Decimal("150")
    start = m1_candles[-1].end_time
    m1_candles = m1_candles + (candle(symbol, "M1", start, *shaped, volume=volume),)
    m5_candles = candles_from_closes(symbol, "M5", m5, end, m5_wick, Decimal("100"))
    if direction == "SELL":
        m1_candles = mirror_candles(m1_candles, base)
        m5_candles = mirror_candles(m5_candles, base)
    return context_from_candle_tuples(symbol, m1_candles, m5_candles, end, spread, profile)


def retest_context(symbol: str = "XAUUSD", end_time: Optional[datetime] = None,
                   hold: bool = True, spread: Decimal = Decimal("0.20"),
                   volume_spike: Decimal = Decimal("200"),
                   profile: Optional[SymbolProfile] = None) -> StrategyContext:
    base = base_price(symbol)
    center = base + Decimal("0.80")
    amplitude = Decimal("0.80")
    m5 = oscillation(center, 80, amplitude, period=8)
    upper = center + amplitude
    m1 = oscillation(center, 58, amplitude * Decimal("0.7"), period=10)
    m1 = m1 + [upper - Decimal("0.30"), upper + Decimal("1.40"), upper + Decimal("1.20"),
               upper + Decimal("0.95")]
    if hold:
        final = (upper + Decimal("0.30"), upper + Decimal("0.90"), upper - Decimal("0.15"),
                 upper + Decimal("0.70"))
    else:
        final = (upper + Decimal("0.30"), upper + Decimal("0.90"), upper - Decimal("0.70"),
                 upper - Decimal("0.60"))
    end = end_time or DEFAULT_END
    m1_candles = candles_from_closes(symbol, "M1", m1, end - timedelta(minutes=1),
                                     Decimal("0.05"), Decimal("100"))
    m1_candles = m1_candles + (candle(symbol, "M1", m1_candles[-1].end_time, *final,
                                      volume=volume_spike),)
    m5_candles = candles_from_closes(symbol, "M5", m5, end, Decimal("0.50"), Decimal("100"))
    return context_from_candle_tuples(symbol, m1_candles, m5_candles, end, spread, profile)


def replay_frame(symbol: str = "XAUUSD", direction: str = "BULLISH",
                 end_time: Optional[datetime] = None, profile: Optional[SymbolProfile] = None,
                 degraded: bool = False) -> ReplayFrame:
    """The trend fixture as a replay frame (snapshot + both completed series)."""
    base = base_price(symbol)
    step, amplitude, wick = Decimal("0.12"), Decimal("0.90"), Decimal("0.70")
    m5 = zigzag_trend(base, 80, step, amplitude)
    m1 = interpolate_m1(m5, 5)
    anchor = m5[-6]
    m1[-4:] = [m5[-1], anchor + step * Decimal("2"), anchor - step * Decimal("2"),
               m5[-1] + step * Decimal("3")]
    if direction == "BEARISH":
        m5 = [(Decimal(2) * base - value).quantize(Decimal("0.01")) for value in m5]
        m1 = [(Decimal(2) * base - value).quantize(Decimal("0.01")) for value in m1]
    end = end_time or DEFAULT_END
    m1_candles = candles_from_closes(symbol, "M1", m1, end, Decimal("0.05"), Decimal("100"))
    m5_candles = candles_from_closes(symbol, "M5", m5, end, wick, Decimal("100"))
    snapshot = make_snapshot(symbol, end, m1_candles[-1], m5_candles[-1], degraded=degraded)
    return ReplayFrame(snapshot, MarketSeries(symbol, "M1", m1_candles, end),
                       MarketSeries(symbol, "M5", m5_candles, end))


def volatility_shock_context(symbol: str = "XAUUSD",
                             end_time: Optional[datetime] = None,
                             profile: Optional[SymbolProfile] = None) -> StrategyContext:
    """Quiet market followed by violent two-sided expansion (unconfirmed shock)."""
    base = base_price(symbol)
    m5_closes = oscillation(base, 60, Decimal("0.20"), period=10)
    m5_closes += [base + (Decimal("4") if index % 2 else Decimal("-4")) for index in range(15)]
    # The shock cools into indecision: expansion exists but is not confirmed by a
    # directional candle, so the regime must refuse to trade it.
    m5_closes += [base + Decimal("0.20"), base - Decimal("0.15"), base + Decimal("0.10")]
    m1_closes = oscillation(base, 60, Decimal("0.20"), period=10)
    m1_closes += [base + (Decimal("3") if index % 2 else Decimal("-3")) for index in range(9)]
    m1_closes += [base + Decimal("0.10"), base - Decimal("0.05"), base + Decimal("0.02")]
    end = end_time or DEFAULT_END
    m5 = candles_from_closes(symbol, "M5", m5_closes, end, Decimal("0.60"), Decimal("100"))
    m1 = candles_from_closes(symbol, "M1", m1_closes, end, Decimal("1.20"), Decimal("100"))
    return context_from_candle_tuples(symbol, m1, m5, end, profile=profile)
