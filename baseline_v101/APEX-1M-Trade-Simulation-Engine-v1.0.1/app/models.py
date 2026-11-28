"""
APEX-1M Typed Datamodels
Phase 1 foundation: typed dataclasses for risk engine, DB schema, and symbol validation.
All models are deliberately minimal - no logic, no methods beyond what's needed
for serialization/deserialization and type safety.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
import numbers
from typing import Optional, Dict, Any, List, ClassVar, Union
from .config import _STALENESS_BY_BASE, M1_BAR_STALE_AFTER_SECONDS


def _is_finite_number(value: Any) -> bool:
    if value is None or isinstance(value, bool) or not isinstance(value, numbers.Real):
        return False
    try:
        return math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


# ── Staleness Thresholds (configurable per instrument) ─────────────────────────
# These are the MAX acceptable age in seconds for broker timestamps
STALENESS_THRESHOLDS = _STALENESS_BY_BASE


def get_staleness_threshold(base_currency: str) -> float:
    """Return protected per-asset age limit; unsupported assets fail stale."""
    from . import config
    return config._STALENESS_BY_BASE.get(base_currency, float("inf"))


# ── SymbolSpec ──────────────────────────────────────────────────────────────
# Captures contract properties needed for symbol validation.
# Never hardcode XM suffixes (.sc, #, etc.); validate by properties only.
@dataclass(frozen=True)
class SymbolSpec:
    """Frozen immutable symbol specification validated at construction."""
    symbol: str
    base_currency: str        # Broker-supplied base currency; no symbol-name inference
    contract_size: float      # Broker-supplied contract size (no hardcoded assumptions)
    tick_size: float
    tick_value: float
    volume_min: float
    volume_max: float
    volume_step: float
    trade_mode_full: bool     # SYMBOL_TRADE_MODE_FULL
    profit_currency: str      # Must equal explicitly supplied account currency
    valid: bool = field(default=False, compare=False, repr=True)

    # Class-level cache of validated symbols (populated by validator)
    _cache: ClassVar[Dict[str, "SymbolSpec"]] = {}

    def __post_init__(self):
        numeric = (self.contract_size, self.tick_size, self.tick_value, self.volume_min,
                   self.volume_max, self.volume_step)
        if not all(_is_finite_number(value) and value > 0 for value in numeric):
            raise ValueError("SymbolSpec numeric properties must be finite positive broker numbers, not bool")

    @classmethod
    def get(cls, symbol: str) -> Optional["SymbolSpec"]:
        """Retrieve cached SymbolSpec by symbol string."""
        return cls._cache.get(symbol.upper())


# ── InstrumentSnapshot ──────────────────────────────────────────────────────
# Runtime snapshot of broker-quoted properties for a symbol at a given time.
@dataclass
class InstrumentSnapshot:
    """Mutable runtime snapshot of broker-quoted symbol properties."""
    symbol: str
    base_currency: str
    contract_size: float
    tick_size: float
    tick_value: float
    volume_min: float
    volume_max: float
    volume_step: float
    trade_mode_full: bool
    profit_currency: str
    spread: float = 0.0         # Current spread at snapshot time
    timestamp: Optional[float] = None  # Must be supplied by the broker adapter when used
    stale: bool = False         # Set if tick_broker_ts or completed_m1_bar_ts too old
    tick_broker_ts: Optional[float] = None  # Last broker tick timestamp
    completed_m1_bar_ts: Optional[float] = None  # Last completed M1 bar timestamp

    def __post_init__(self):
        positive = (self.contract_size, self.tick_size, self.tick_value, self.volume_min,
                    self.volume_max, self.volume_step)
        optional_timestamps = (self.timestamp, self.tick_broker_ts, self.completed_m1_bar_ts)
        if not all(_is_finite_number(value) and value > 0 for value in positive):
            raise ValueError("InstrumentSnapshot numeric properties must be finite positive broker numbers, not bool")
        if not _is_finite_number(self.spread) or self.spread < 0:
            raise ValueError("InstrumentSnapshot spread must be a finite non-negative number, not bool")
        if any(value is not None and not _is_finite_number(value) for value in optional_timestamps):
            raise ValueError("InstrumentSnapshot timestamps must be finite numeric values, not bool")

    def is_stale(self, broker_now_ts: Optional[float] = None,
                 max_age_seconds: Optional[float] = None,
                 max_bar_age_seconds: float = M1_BAR_STALE_AFTER_SECONDS) -> bool:
        """Tick uses instrument threshold; completed_m1_bar_ts is the bar-close time
        and uses a separate 90-second limit (a normal completed M1 bar is older than 15s).
        """
        if broker_now_ts is None or self.tick_broker_ts is None or self.completed_m1_bar_ts is None:
            return True
        if max_age_seconds is None:
            max_age_seconds = get_staleness_threshold(self.base_currency)
        else:
            try:
                max_age_seconds = min(max_age_seconds, get_staleness_threshold(self.base_currency))
            except (TypeError, ValueError):
                return True
        try:
            from . import config
            max_bar_age_seconds = min(max_bar_age_seconds, config.M1_BAR_STALE_AFTER_SECONDS)
        except (TypeError, ValueError):
            return True
        if self.base_currency not in _STALENESS_BY_BASE:
            return True
        values = (broker_now_ts, self.tick_broker_ts, self.completed_m1_bar_ts,
                  max_age_seconds, max_bar_age_seconds)
        import math
        if not all(_is_finite_number(v) for v in values) or max_age_seconds <= 0 or max_bar_age_seconds <= 0:
            return True
        if self.tick_broker_ts > broker_now_ts or self.completed_m1_bar_ts > broker_now_ts:
            return True
        return (broker_now_ts - self.tick_broker_ts > max_age_seconds or
                broker_now_ts - self.completed_m1_bar_ts > max_bar_age_seconds)



# ── ApexPosition ────────────────────────────────────────────────────────────
# Represents an APEX-engineered open position (Magic=2002).
@dataclass
class ApexPosition:
    """APEX-engineered open position (Magic=2002)."""
    ticket: int
    symbol: str
    magic: int = 2002
    direction: str = ""         # "BUY" or "SELL"
    volume: float = 0.0
    open_price: float = 0.0
    sl: float = 0.0             # Mandatory broker-side Stop-Loss
    tp: float = 0.0             # Mandatory broker-side Take-Profit
    open_time: Optional[float] = None  # Populate only from broker snapshot, never local wall clock
    entry_intent_id: str = ""   # Deterministic client_intent_id for idempotency
    commission: float = 0.0
    swap: float = 0.0
    swiss_flag: bool = False    # Internal flag for tracking
    contract_size: Optional[float] = None  # Must be copied from a validated broker SymbolSpec

    def _validated_contract_size(self) -> float:
        value = self.contract_size
        if not _is_finite_number(value) or float(value) <= 0:
            raise ValueError("position PnL requires a finite positive broker contract_size")
        return float(value)

    def pnl_current(self, current_price: float) -> float:
        """Calculate current PnL for this position at given price."""
        contract_size = self._validated_contract_size()
        if not all(_is_finite_number(v) for v in
                   (current_price, self.open_price, self.volume, self.commission, self.swap)):
            raise ValueError("position PnL inputs must be finite numeric values, not bool")
        if self.direction not in {"BUY", "SELL"}:
            raise ValueError("position direction must be BUY or SELL")
        if self.direction == "BUY":
            return (current_price - self.open_price) * self.volume * contract_size - self.swap - self.commission
        elif self.direction == "SELL":
            return (self.open_price - current_price) * self.volume * contract_size - self.swap - self.commission
        raise ValueError("position direction must be BUY or SELL")

    def pnl_realized_estimate(self) -> float:
        """Simulation estimate at the nearer SL/TP; never use for broker accounting."""
        contract_size = self._validated_contract_size()
        if self.direction not in {"BUY", "SELL"}:
            raise ValueError("position direction must be BUY or SELL")
        if not all(_is_finite_number(v) for v in
                   (self.open_price, self.volume, self.sl, self.tp, self.commission, self.swap)):
            raise ValueError("position PnL inputs must be finite numeric values, not bool")
        if self.sl > 0 and self.tp > 0:
            if self.direction == "BUY" and not (self.sl < self.open_price < self.tp):
                raise ValueError("BUY estimate requires SL < open < TP")
            if self.direction == "SELL" and not (self.tp < self.open_price < self.sl):
                raise ValueError("SELL estimate requires TP < open < SL")
        if self.direction == "BUY":
            # Hit TP or SL - we use the closer of the two
            dist_sl = abs(self.open_price - self.sl)
            dist_tp = abs(self.tp - self.open_price)
            if dist_sl < dist_tp:
                # Stop-loss hit
                return (self.sl - self.open_price) * self.volume * contract_size - self.swap - self.commission
            else:
                # Take-profit hit
                return (self.tp - self.open_price) * self.volume * contract_size - self.swap - self.commission
        elif self.direction == "SELL":
            dist_sl = abs(self.sl - self.open_price)
            dist_tp = abs(self.open_price - self.tp)
            if dist_sl < dist_tp:
                # Stop-loss hit: a short profits when price falls, so (open - exit).
                return (self.open_price - self.sl) * self.volume * contract_size - self.swap - self.commission
            else:
                # Take-profit hit: a short below entry realizes (open - exit).
                return (self.open_price - self.tp) * self.volume * contract_size - self.swap - self.commission
        raise ValueError("position direction must be BUY or SELL")

    def pnl_realized(self) -> float:
        """Deprecated compatibility alias for the hypothetical SL/TP estimate."""
        return self.pnl_realized_estimate()


# ── ForeignPosition ──────────────────────────────────────────────────────────
# Represents a non-APEX position (e.g., baseline EA Magic=1001 or manual).
@dataclass
class ForeignPosition:
    """Non-APEX position on the target symbol (e.g., baseline EA or manual)."""
    ticket: int
    symbol: str
    magic: int
    direction: str = ""         # "BUY" or "SELL"
    volume: float = 0.0
    open_price: float = 0.0
    sl: float = 0.0
    tp: float = 0.0
    open_time: Optional[float] = None  # Populate only from broker snapshot, never local wall clock


# ── AccountSnapshot ──────────────────────────────────────────────────────────
@dataclass
class AccountSnapshot:
    """Current account state captured at a point in time."""
    time: float
    equity: float
    balance: float
    margin: float
    free_margin: float
    used_margin: float
    margin_level: float
    drawn_today: float         # APEX-isolated net PnL drawn today
    total_dd_today: float      # Total account equity drawdown today (realized + floating + commission + swap)
    positions_open: int
    trades_today: int

    # Risk decision fields
    can_trade: bool = True
    risk_percent_used: float = 0.0
    daily_drawn_percent: float = 0.0

    def __post_init__(self):
        numeric = (self.time, self.equity, self.balance, self.margin, self.free_margin,
                   self.used_margin, self.margin_level, self.drawn_today, self.total_dd_today,
                   self.risk_percent_used, self.daily_drawn_percent)
        if not all(_is_finite_number(value) for value in numeric):
            raise ValueError("AccountSnapshot numeric fields must be finite real numbers, not bool")
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 0
               for value in (self.positions_open, self.trades_today)):
            raise ValueError("AccountSnapshot counts must be non-negative integers, not bool")


# ── TradeProposal ───────────────────────────────────────────────────────────
@dataclass
class TradeProposal:
    """Structured trade proposal emerging from strategy/ML signal layer."""
    asset: str                  # "XAUUSD", "BTCUSD", "ETHUSD"
    direction: str              # "BUY" or "SELL"
    entry_price: float
    sl: float                   # Mandatory stop-loss
    tp: float                   # Mandatory take-profit
    volume: float               # Calculated position size
    intent_id: str              # Deterministic: APEX1M_<ASSET>_<PLAYBOOK>_<BAR_TS>_<DIR>
    playbook: str               # Which strategy playbook generated this
    bar_ts: int                 # Bar timestamp when signal fired
    confidence: float = 1.0     # ML confidence (0-1), never overrides risk invariants
    timestamp: Optional[float] = None  # Must be supplied by the broker adapter when used

    def __post_init__(self):
        numeric = (self.entry_price, self.sl, self.tp, self.volume, self.confidence)
        if not all(_is_finite_number(value) for value in numeric):
            raise ValueError("TradeProposal numeric fields must be finite real numbers, not bool")
        if self.timestamp is not None and not _is_finite_number(self.timestamp):
            raise ValueError("TradeProposal timestamp must be a finite real number, not bool")
        if isinstance(self.bar_ts, bool) or not isinstance(self.bar_ts, int):
            raise ValueError("TradeProposal bar_ts must be an integer broker timestamp, not bool")
        if self.asset not in {"XAUUSD", "BTCUSD", "ETHUSD"}:
            raise ValueError("TradeProposal asset must be a supported canonical asset")
        if self.direction not in {"BUY", "SELL"}:
            raise ValueError("TradeProposal direction must be BUY or SELL")
        if not all(isinstance(value, str) and value.strip() for value in
                   (self.intent_id, self.playbook)):
            raise ValueError("TradeProposal intent_id and playbook must be non-empty strings")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("TradeProposal confidence must be between zero and one")

    def validate_sl_tp_distance(self, spread: float) -> bool:
        """
        Validate spread-to-SL guard: reject if spread / sl_distance > 0.20.
        Returns True if trade passes the guard.
        """
        if not all(_is_finite_number(v) for v in (spread, self.entry_price, self.sl)):
            return False
        sl_distance = abs(self.entry_price - self.sl)
        if sl_distance == 0:
            return False
        ratio = spread / sl_distance
        return ratio <= 0.20


# ── RiskDecision ────────────────────────────────────────────────────────────
@dataclass
class RiskDecision:
    """Output of the 8-level hierarchical risk gate."""
    approved: bool
    reason: str
    risk_percent: float
    daily_drawn_percent: float
    concurrent_positions: int
    trades_today: int
    loss_streak: int
    should_pause: bool  # True if 3-consecutive-loss cooldown active
    foreign_position_blocked: bool  # Netting guard triggered
    min_lot_skipped: bool  # 0.01 risks >0.5% equity
    spread_guard_failed: bool
    symbol_invalid: bool
    intent_id: str = ""  # For idempotency recording


@dataclass(frozen=True)
class DealPnLComponents:
    """Signed per-deal account-currency accounting; costs/slippage use their signed PnL effects."""
    gross_pnl: float
    commission_pnl: float
    swap_pnl: float
    fees_pnl: float
    slippage_pnl: float
    currency: str
    unit: str = "account_currency"

    def __post_init__(self):
        values = (self.gross_pnl, self.commission_pnl, self.swap_pnl,
                  self.fees_pnl, self.slippage_pnl)
        if not all(_is_finite_number(value) for value in values):
            raise ValueError("deal PnL components must be finite real numbers, not bool")
        if not isinstance(self.currency, str) or not self.currency.strip():
            raise ValueError("deal currency must be a non-empty broker-reported currency")
        if self.unit != "account_currency":
            raise ValueError("deal component unit must be account_currency")

    @property
    def net_pnl(self) -> float:
        return self.gross_pnl + self.commission_pnl + self.swap_pnl + self.fees_pnl + self.slippage_pnl
