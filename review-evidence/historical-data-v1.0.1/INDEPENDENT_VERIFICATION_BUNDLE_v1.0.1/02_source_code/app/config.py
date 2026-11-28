"""
APEX-1M Configuration - Immutable Risk Constants & Execution Mode
STRICT CAPITAL PROTECTION INVARIANTS
- Fixed risk: 0.5% of account equity per trade (cannot be overridden by ML)
- Daily drawdown lock: 2.0% maximum daily loss (enforced on APEX-isolated net PnL + total account equity)
- Concurrency cap: Maximum 1 open APEX position (Magic=2002) across all instruments
- Daily trade cap: Maximum 5 executed trades per broker calendar day
- Loss streak breaker: 3 consecutive losses trigger mandatory 30-minute pause
- No martingale, grid, averaging down, or recovery sizing
- Every trade requires mandatory broker-side SL and TP
- Supported instruments: XAUUSD, BTCUSD, ETHUSD
- Spread guard: Reject entries if current_spread / sl_distance > 0.20
- HMAC-SHA256 audit logging with persistent key
"""

import os
import sys
import types
from dataclasses import dataclass
import hashlib
import hmac
import json
from enum import Enum, auto
from pathlib import Path
from typing import Union, Dict, Any, Optional
from types import MappingProxyType


# ── ExecutionMode Enum ──────────────────────────────────────────────────────
class ExecutionMode(Enum):
    SHADOW_SIM = auto()       # Default: shadow simulation, no order placement
    LIVE_BLOCKED = auto()     # Live execution structurally blocked - cannot be enabled by single env var

    def __str__(self):
        return self.name


# ── Immutable Risk Constants ────────────────────────────────────────────────
# These MUST NOT be overridden by ML confidence, policies, or environment variables
@dataclass(frozen=True)
class _RiskLimits:
    risk_fixed_percent: float = 0.5
    max_daily_drawdown: float = 2.0
    max_concurrent_positions: int = 1
    max_daily_trades: int = 5
    loss_streak_breaker: int = 3
    spread_sl_guard_ratio: float = 0.20


RISK_LIMITS = _RiskLimits()
RISK_FIXED_PERCENT = RISK_LIMITS.risk_fixed_percent
MAX_DAILY_DRAWDOWN = RISK_LIMITS.max_daily_drawdown
MAX_CONCURRENT_POSITIONS = RISK_LIMITS.max_concurrent_positions
MAX_DAILY_TRADES = RISK_LIMITS.max_daily_trades
LOSS_STREAK_BREAKER = RISK_LIMITS.loss_streak_breaker
SPREAD_SL_GUARD_RATIO = RISK_LIMITS.spread_sl_guard_ratio
_STALENESS_BY_BASE = MappingProxyType({"XAU": 20.0, "BTC": 15.0, "ETH": 15.0})
M1_BAR_STALE_AFTER_SECONDS = 90.0  # completed_m1_bar_broker_ts is broker time at bar close
POSITION_RESERVATION_TTL_SECONDS = 30.0  # broker-time lease before submission only
MAX_FORWARD_DATE_SKIP_DAYS = 7  # unauthorized rollover may skip weekends only, never a trading weekday
MAX_DAY_START_EQUITY_DEVIATION_RATIO = 0.50  # day-start denominators must stay plausible vs observed equity
UNRESOLVED_DEAL_MAX_AGE_SECONDS = 900.0  # partial-close reconciliation window before new entries are blocked


class _ProtectedConfigModule(types.ModuleType):
    _immutable = frozenset(("RISK_FIXED_PERCENT", "MAX_DAILY_DRAWDOWN", "MAX_CONCURRENT_POSITIONS",
                            "MAX_DAILY_TRADES", "LOSS_STREAK_BREAKER", "SPREAD_SL_GUARD_RATIO", "RISK_LIMITS",
                            "M1_BAR_STALE_AFTER_SECONDS", "POSITION_RESERVATION_TTL_SECONDS",
                            "MAX_FORWARD_DATE_SKIP_DAYS", "MAX_DAY_START_EQUITY_DEVIATION_RATIO",
                            "UNRESOLVED_DEAL_MAX_AGE_SECONDS", "_STALENESS_BY_BASE"))

    def __setattr__(self, name, value):
        if name in self._immutable and name in self.__dict__:
            raise AttributeError("capital-protection policy is immutable")
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _ProtectedConfigModule

# ── HMAC-SHA256 Key Management ─────────────────────────────────────────────
# Key stored at: ~/.config/apex-1m/audit_hmac.key
# Rotation: Never rotate without explicit override; HMAC-SHA256 verification of all payloads

def _get_hmac_key_path():
    key_dir = Path.home() / ".config" / "apex-1m"
    key_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(key_dir, 0o700)
    except OSError:
        pass
    return key_dir / "audit_hmac.key"


def get_hmac_key() -> bytes:
    """Return the single canonical 32-byte HMAC key, stored with mode 0600."""
    path = _get_hmac_key_path()
    if path.exists():
        key = path.read_bytes()
        if len(key) != 32:
            raise RuntimeError("Invalid HMAC key length; refusing to sign audit data")
        os.chmod(path, 0o600)
        return key
    key = os.urandom(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = path.read_bytes()
        if len(key) != 32:
            raise RuntimeError("Invalid concurrently-created HMAC key")
        os.chmod(path, 0o600)
        return key
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(key)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise
    return key


def _canonical_payload(payload: dict) -> bytes:
    if not isinstance(payload, dict):
        raise TypeError("HMAC payload must be a dict")
    clean = {k: v for k, v in payload.items() if k != "hmac_sha256"}
    return json.dumps(clean, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sign_payload(payload: dict) -> str:
    return hmac.new(get_hmac_key(), _canonical_payload(payload), hashlib.sha256).hexdigest()


def verify_hmac(payload: dict, sig: str) -> bool:
    if not isinstance(sig, str) or len(sig) != 64:
        return False
    try:
        expected = sign_payload(payload)
    except (TypeError, ValueError, RuntimeError):
        return False
    return hmac.compare_digest(expected, sig)


def payload_to_bytes(payload: dict) -> bytes:
    return _canonical_payload(payload)


HMAC_ALGO = "SHA256"


# ── Account & Environment Detection ─────────────────────────────────────────
def is_live_account_blocked() -> bool:
    """
    Structural block for LIVE account execution.
    LIVE execution is NEVER enabled via a single environment variable alone.
    This function provides defense-in-depth checking.
    Returns True if LIVE execution is blocked (which is the default state).
    """
    # Check for explicit LIVE mode - structurally blocked
    env_mode = os.environ.get("APEX_EXECUTION_MODE", "").upper()
    if env_mode == "LIVE":
        return True

    # Check for any attempt to bypass via env var
    if env_mode and env_mode != "SHADOW_SIM":
        return True

    # Default: SHADOW_SIM is the only enabled mode, LIVE is structurally blocked
    return True


def get_execution_mode() -> ExecutionMode:
    """Return the current execution mode based on environment."""
    env_mode = os.environ.get("APEX_EXECUTION_MODE", "").upper()
    if env_mode == "LIVE":
        return ExecutionMode.LIVE_BLOCKED
    # Any non-empty value other than SHADOW_SIM is fail-closed.
    if env_mode not in ("", "SHADOW_SIM"):
        return ExecutionMode.LIVE_BLOCKED
    return ExecutionMode.SHADOW_SIM


# ── Constant exports ────────────────────────────────────────────────────────
__all__ = [
    "ExecutionMode",
    "RISK_FIXED_PERCENT",
    "MAX_DAILY_DRAWDOWN",
    "MAX_CONCURRENT_POSITIONS",
    "MAX_DAILY_TRADES",
    "LOSS_STREAK_BREAKER",
    "SPREAD_SL_GUARD_RATIO",
    "MAX_FORWARD_DATE_SKIP_DAYS",
    "MAX_DAY_START_EQUITY_DEVIATION_RATIO",
    "UNRESOLVED_DEAL_MAX_AGE_SECONDS",
    "is_live_account_blocked",
    "get_execution_mode",
    "get_hmac_key",
    "verify_hmac",
    "sign_payload",
    "payload_to_bytes",
    "HMAC_ALGO",
]
