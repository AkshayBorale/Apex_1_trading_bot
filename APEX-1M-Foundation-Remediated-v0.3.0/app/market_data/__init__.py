"""Offline market-data API; no terminal, broker, network, or execution integration.

HistoricalReplay owns its virtual clock; external mutation of an owned clock is blocked.
"""
from .clock import Clock, ReplayClock, SystemClock
from .config import MarketDataConfig
from .engine import HistoricalReplay, MarketDataEngine
from .models import (
    CandleStatus, DataQuality, MarketCandle, MarketMode, MarketSnapshot,
    MarketTick, QualityState, SpreadMetrics, SymbolMetadata,
)
from .providers import (
    CSVMarketDataProvider, FutureXMDemoProvider, MarketDataProvider,
    SyntheticMarketDataProvider,
)
from .repository import (
    MarketDataRepository, MetadataHistoryLoadResult, MetadataLoadResult, deserialize_symbol_metadata,
    serialize_symbol_metadata,
)
from .validation import validate_candle_interval, validate_observation_timestamp

__all__ = [
    "CandleStatus", "Clock", "CSVMarketDataProvider", "DataQuality",
    "FutureXMDemoProvider", "HistoricalReplay", "MarketCandle",
    "MarketDataConfig", "MarketDataEngine", "MarketDataProvider",
    "MarketDataRepository", "MarketMode", "MarketSnapshot", "MarketTick",
    "MetadataHistoryLoadResult", "MetadataLoadResult", "QualityState", "ReplayClock", "SpreadMetrics",
    "SymbolMetadata", "SyntheticMarketDataProvider", "SystemClock",
    "deserialize_symbol_metadata", "serialize_symbol_metadata",
    "validate_candle_interval", "validate_observation_timestamp",
]
