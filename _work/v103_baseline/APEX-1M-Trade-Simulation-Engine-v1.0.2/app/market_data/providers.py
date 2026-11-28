"""Local CSV and deterministic synthetic providers. XM provider is protocol only."""
import csv
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Protocol, Iterable
from .models import MarketTick, MarketCandle, CandleStatus
from .clock import SystemClock, require_utc
from .validation import validate_candle_interval, validate_observation_timestamp

class MarketDataProvider(Protocol):
    def ticks(self)->Iterable[MarketTick]: ...
    def candles(self)->Iterable[MarketCandle]: ...

def _time(value):
    if not isinstance(value,str): raise ValueError("timestamp required")
    text=value.replace("Z","+00:00")
    result=datetime.fromisoformat(text)
    if result.tzinfo is None or result.utcoffset() is None: raise ValueError("timezone required")
    return result
def _decimal(value):
    if isinstance(value,bool): raise ValueError("boolean numeric value")
    d=Decimal(str(value))
    if not d.is_finite(): raise ValueError("non-finite numeric value")
    return d

class CSVMarketDataProvider:
    """Parse local CSV, preserving source order and reporting `(row, reason)` errors."""
    def __init__(self, path, kind, source="CSV_LOCAL", columns=None, clock=None,
                 clock_skew_seconds=2, symbols=None):
        if kind not in ("tick", "candle"):
            raise ValueError("kind must be 'tick' or 'candle'")
        if type(clock_skew_seconds) is not int or clock_skew_seconds < 0:
            raise ValueError("clock_skew_seconds must be a nonnegative integer")
        if type(source) is not str or not source or source.strip() != source:
            raise ValueError("source must be a non-empty identifier")
        self.path = Path(path)
        self.kind = kind
        self.source = source
        self.columns = dict(columns or {})
        if any(type(key) is not str or not key or type(value) is not str or not value for key, value in self.columns.items()):
            raise ValueError("column mappings require non-empty string names")
        self.clock = SystemClock() if clock is None else clock
        if not callable(self.clock) and not callable(getattr(self.clock, "now", None)):
            raise ValueError("clock must be callable or implement now()")
        self.clock_skew_seconds = clock_skew_seconds
        self.symbols = None if symbols is None else tuple(symbols)
        if self.symbols is not None and (not self.symbols or any(type(symbol) is not str or not symbol or symbol.strip() != symbol for symbol in self.symbols) or len(set(self.symbols)) != len(self.symbols)):
            raise ValueError("symbols must be unique non-empty identifiers")
        self.rejected = []
        self._ticks = []
        self._candles = []
    def _col(self,name): return self.columns.get(name,name)
    def _now(self):
        value = self.clock.now() if hasattr(self.clock, "now") else self.clock()
        return require_utc(value)

    def load(self, *, replay_clock=None):
        """Load with trusted import clock; replay clock is explicit and replay-only."""
        self.rejected.clear()
        self._ticks.clear()
        self._candles.clear()
        reference = self._now() if replay_clock is None else require_utc(replay_clock)
        seen = set()
        prior = {}
        with self.path.open(newline="",encoding="utf-8") as handle:
            for line,row in enumerate(csv.DictReader(handle),2):
                try:
                    if self.kind=="tick":
                        symbol = str(row[self._col("symbol")])
                        source_timestamp = _time(row[self._col("timestamp")])
                        timestamp_result = validate_observation_timestamp(source_timestamp, reference, self.clock_skew_seconds)
                        if not timestamp_result.valid: raise ValueError(timestamp_result.code)
                        bid = _decimal(row[self._col("bid")])
                        ask = _decimal(row[self._col("ask")])
                        sequence = int(row[self._col("sequence")]) if self._col("sequence") in row and row[self._col("sequence")] else None
                        item=MarketTick(symbol,bid,ask,source_timestamp,self.source,sequence)
                        if self.symbols is not None and item.symbol not in self.symbols: raise ValueError("SYMBOL_NOT_ENABLED")
                        key=(item.source,item.symbol,item.source_sequence) if item.source_sequence is not None else (item.source,item.symbol,item.source_timestamp,item.bid,item.ask)
                        if key in seen: raise ValueError("DUPLICATE_TICK")
                        stream = (item.source, item.symbol)
                        last = prior.get(stream)
                        if last is not None and item.source_timestamp < last[0]: raise ValueError("OUT_OF_ORDER_TICK")
                        if last is not None and last[1] is not None and item.source_sequence is not None and item.source_sequence <= last[1]: raise ValueError("OUT_OF_ORDER_SEQUENCE")
                        self._ticks.append(item)
                        last_sequence = item.source_sequence if item.source_sequence is not None else (last[1] if last is not None else None)
                        prior[stream] = (item.source_timestamp, last_sequence)
                    elif self.kind=="candle":
                        start_time = _time(row[self._col("start_time")])
                        end_time = _time(row[self._col("end_time")])
                        for observation_time in (start_time, end_time):
                            timestamp_result = validate_observation_timestamp(observation_time, reference, self.clock_skew_seconds)
                            if not timestamp_result.valid: raise ValueError(timestamp_result.code)
                        status=CandleStatus(str(row.get(self._col("status"),"COMPLETE")))
                        item=MarketCandle(str(row[self._col("symbol")]),str(row.get(self._col("timeframe"),"M1")),_decimal(row[self._col("open")]),_decimal(row[self._col("high")]),_decimal(row[self._col("low")]),_decimal(row[self._col("close")]),start_time,end_time,self.source,status,_decimal(row[self._col("volume")]) if row.get(self._col("volume")) else None)
                        if self.symbols is not None and item.symbol not in self.symbols: raise ValueError("SYMBOL_NOT_ENABLED")
                        interval_result = validate_candle_interval(item.start_time, item.end_time, item.timeframe)
                        if not interval_result.valid: raise ValueError(interval_result.code)
                        key=(item.symbol,item.timeframe,item.start_time)
                        if key in seen: raise ValueError("DUPLICATE_CANDLE")
                        order=(item.symbol,item.timeframe); last=prior.get(order)
                        if last and item.start_time<last[0]: raise ValueError("OUT_OF_ORDER_CANDLE")
                        if last and item.start_time<last[1]: raise ValueError("OVERLAPPING_CANDLE")
                        prior[order]=(item.start_time,item.end_time)
                        self._candles.append(item)
                    else: raise ValueError("unsupported CSV kind")
                    seen.add(key)
                except (KeyError,ValueError,InvalidOperation) as exc: self.rejected.append((line,str(exc)))
        return self
    def ticks(self): return tuple(self._ticks)
    def candles(self): return tuple(self._candles)

class SyntheticMarketDataProvider:
    """Seeded fixture generator; source label is always SYNTHETIC_FIXTURE."""
    SCENARIOS = frozenset({"random", "trending", "missing_ticks", "stale", "out_of_order_ticks", "duplicate_ticks", "invalid_bid_ask", "spread_widening", "breakout", "high_volatility", "low_volatility"})
    def __init__(self,seed,scenario,symbol="SYNTH",start=None,count=20):
        if type(seed) is not int or type(count) is not int or count < 0: raise ValueError("seed and nonnegative count must be integers")
        if type(scenario) is not str or scenario not in self.SCENARIOS: raise ValueError("unsupported synthetic scenario")
        if not isinstance(symbol,str) or not symbol or symbol.strip()!=symbol: raise ValueError("invalid synthetic symbol")
        self.seed=seed;self.scenario=scenario;self.symbol=symbol;self.start=require_utc(start or datetime(2026,1,1,tzinfo=timezone.utc));self.count=count
    def ticks(self):
        rng=random.Random(self.seed); price=Decimal("100.00000"); output=[]
        for i in range(self.count):
            if self.scenario=="missing_ticks" and i in (5,6): continue
            delta=Decimal(str(rng.choice([-1,0,1])))/Decimal("10000")
            if self.scenario=="trending": delta=Decimal("0.00100")
            if self.scenario=="breakout" and i>=self.count//2: delta=Decimal("0.01000")
            if self.scenario=="high_volatility": delta=Decimal(str(rng.randint(-20,20)))/Decimal("10000")
            if self.scenario=="low_volatility": delta=Decimal("0.00001")
            price+=delta; spread=Decimal("0.00020") if self.scenario!="spread_widening" or i<self.count//2 else Decimal("0.01000")
            timestamp=self.start+timedelta(seconds=i)
            if self.scenario=="stale": timestamp-=timedelta(hours=2)
            if self.scenario=="out_of_order_ticks" and i==self.count-1: timestamp=self.start
            bid=price; ask=price+spread
            if self.scenario=="invalid_bid_ask" and i==self.count-1: ask=bid-Decimal("0.01")
            output.append(MarketTick(self.symbol,bid,ask,timestamp,"SYNTHETIC_FIXTURE",i))
        if self.scenario=="duplicate_ticks" and output: output.append(output[-1])
        return tuple(output)
    def candles(self): return ()

class FutureXMDemoProvider:
    """Contract placeholder only: no MetaTrader import, terminal initialization, or connection."""
    def ticks(self): raise NotImplementedError("Future XM Demo integration is not implemented")
    def candles(self): raise NotImplementedError("Future XM Demo integration is not implemented")
