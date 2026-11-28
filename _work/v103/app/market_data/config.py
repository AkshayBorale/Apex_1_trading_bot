"""Immutable, exact-type, local-only market-data configuration."""
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class MarketDataConfig:
    """Thresholds use seconds, days, and spread ticks; symbols are case-sensitive."""

    symbols: tuple
    tick_stale_seconds: int = 30
    candle_stale_seconds: int = 180
    gap_seconds: int = 120
    price_basis: str = "MID"
    spread_warning_ticks: Decimal = Decimal("10")
    spread_reject_ticks: Decimal = Decimal("100")
    duplicate_policy: str = "REJECT"
    retention_days: int = 30
    clock_skew_seconds: int = 2
    require_m5: bool = True

    def __post_init__(self):
        if not isinstance(self.symbols, (tuple, list)):
            raise ValueError("symbols must be a tuple or list")
        symbols = tuple(self.symbols)
        if not symbols or any(type(symbol) is not str or not symbol or symbol.strip() != symbol for symbol in symbols):
            raise ValueError("symbols must be non-empty strings without surrounding whitespace")
        if len(set(symbols)) != len(symbols):
            raise ValueError("duplicate symbols are not allowed")
        object.__setattr__(self, "symbols", symbols)
        for name in ("tick_stale_seconds", "candle_stale_seconds", "gap_seconds"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer number of seconds")
        if type(self.clock_skew_seconds) is not int or self.clock_skew_seconds < 0:
            raise ValueError("clock_skew_seconds must be a nonnegative integer number of seconds")
        if type(self.retention_days) is not int or self.retention_days < 0:
            raise ValueError("retention_days must be a nonnegative integer")
        if type(self.require_m5) is not bool:
            raise ValueError("require_m5 must be bool")
        if self.price_basis not in ("BID", "ASK", "MID") or self.duplicate_policy != "REJECT":
            raise ValueError("invalid price basis or duplicate policy")
        for name in ("spread_warning_ticks", "spread_reject_ticks"):
            value = getattr(self, name)
            if type(value) is not Decimal or not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be a finite nonnegative Decimal number of ticks")
        if self.spread_warning_ticks > self.spread_reject_ticks:
            raise ValueError("spread warning threshold must not exceed rejection threshold")
