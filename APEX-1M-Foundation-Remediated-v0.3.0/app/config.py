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
# Key custody is fail-closed: POSIX directory descriptors, no symlinks,
# owner/mode verification, atomic publication and directory fsync.

import secrets
import stat

_HMAC_KEY_FILENAME = "audit_hmac.key"
_HMAC_TEMP_PREFIX = ".audit_hmac.key."
_HMAC_TEMP_SUFFIX = ".tmp"


def _directory_open_flags():
    """Return flags required for race-resistant POSIX directory traversal."""
    if os.name != "posix" or not all(hasattr(os, name) for name in ("O_NOFOLLOW", "O_DIRECTORY")):
        raise RuntimeError("HMAC key custody requires POSIX O_NOFOLLOW and O_DIRECTORY support")
    if os.open not in os.supports_dir_fd or os.mkdir not in os.supports_dir_fd:
        raise RuntimeError("HMAC key custody requires dir_fd-safe filesystem operations")
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _verify_key_directory(fd: int, component: str, uid: int, is_final: bool) -> None:
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode):
        raise RuntimeError(f"HMAC key path component is not a directory: {component}")
    if info.st_uid != uid:
        raise RuntimeError(f"HMAC key directory has unexpected owner: {component}")
    mode = stat.S_IMODE(info.st_mode)
    if is_final:
        if mode != 0o700:
            raise RuntimeError("HMAC key directory must have exact mode 0700")
    elif component == ".config":
        if mode & 0o700 != 0o700 or mode & 0o022:
            raise RuntimeError("HMAC .config directory must be user-accessible and not group/world-writable")


def _open_directory_chain(directory: Path, *, create: bool = False) -> int:
    """Open every path component without following symlinks; return final dir fd."""
    flags = _directory_open_flags()
    target = Path(directory).absolute()
    if not target.is_absolute():
        raise RuntimeError("HMAC key directory must be absolute")
    uid = os.getuid()
    parts = target.parts
    fd = os.open(target.anchor, flags)
    try:
        for index, component in enumerate(parts[1:]):
            try:
                child = os.open(component, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise RuntimeError(f"HMAC key directory component is missing: {component}")
                try:
                    os.mkdir(component, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                else:
                    try:
                        os.fsync(fd)
                    except OSError as exc:
                        raise RuntimeError("Unable to fsync HMAC parent directory after creation") from exc
                child = os.open(component, flags, dir_fd=fd)
            try:
                is_final = index == len(parts[1:]) - 1
                if component == ".config" or is_final:
                    _verify_key_directory(child, component, uid, is_final)
            except BaseException:
                os.close(child)
                raise
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _get_hmac_key_path():
    """Create/verify the private key directory and return the canonical key path."""
    key_dir = Path.home() / ".config" / "apex-1m"
    try:
        fd = _open_directory_chain(key_dir, create=True)
    except RuntimeError:
        raise
    except OSError as exc:
        raise RuntimeError("Unable to securely create or open HMAC key directory") from exc
    os.close(fd)
    return key_dir / _HMAC_KEY_FILENAME


def _open_hmac_key_directory(path: Path) -> int:
    try:
        return _open_directory_chain(Path(path).parent, create=False)
    except RuntimeError:
        raise
    except OSError as exc:
        raise RuntimeError("Unable to securely open HMAC key directory") from exc


def _cleanup_published_temp_link(directory_fd: int, key_stat) -> None:
    """Remove a crashed creator's temp hardlink only when it is the same inode."""
    try:
        names = os.listdir(directory_fd)
    except OSError as exc:
        raise RuntimeError("Unable to inspect HMAC key directory") from exc
    for name in names:
        if not (name.startswith(_HMAC_TEMP_PREFIX) and name.endswith(_HMAC_TEMP_SUFFIX)):
            continue
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0),
                         dir_fd=directory_fd)
        except OSError:
            continue
        try:
            temp_stat = os.fstat(fd)
            same_inode = (temp_stat.st_dev == key_stat.st_dev and temp_stat.st_ino == key_stat.st_ino)
        finally:
            os.close(fd)
        if same_inode:
            try:
                os.unlink(name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise RuntimeError("Unable to remove stale HMAC key publication link") from exc


def _read_hmac_key_at(directory_fd: int) -> Optional[bytes]:
    try:
        fd = os.open(_HMAC_KEY_FILENAME,
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0),
                     dir_fd=directory_fd)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError("HMAC key is inaccessible or is a symlink; refusing to sign") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError("HMAC key must be a regular file")
        if info.st_uid != os.getuid():
            raise RuntimeError("HMAC key has unexpected owner")
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise RuntimeError("HMAC key file must have exact mode 0600")
        if info.st_size != 32:
            raise RuntimeError("Invalid HMAC key length; refusing to sign audit data")
        _cleanup_published_temp_link(directory_fd, info)
        info = os.fstat(fd)
        if info.st_nlink != 1:
            raise RuntimeError("HMAC key must not have unexpected hard links")
        key = os.read(fd, 33)
        if len(key) != 32:
            raise RuntimeError("Invalid HMAC key length; refusing to sign audit data")
        return key
    finally:
        os.close(fd)


def get_hmac_key() -> bytes:
    """Return a securely stored 32-byte HMAC key; unsafe custody fails closed."""
    path = _get_hmac_key_path()
    directory_fd = _open_hmac_key_directory(path)
    temp_name = None
    try:
        existing = _read_hmac_key_at(directory_fd)
        if existing is not None:
            return existing

        key = os.urandom(32)
        temp_name = _HMAC_TEMP_PREFIX + secrets.token_hex(16) + _HMAC_TEMP_SUFFIX
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(temp_name, flags, 0o600, dir_fd=directory_fd)
        except OSError as exc:
            raise RuntimeError("Unable to create private temporary HMAC key") from exc
        try:
            os.fchmod(fd, 0o600)
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600):
                raise RuntimeError("Temporary HMAC key has unsafe owner or permissions")
            view = memoryview(key)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise RuntimeError("Short write while creating HMAC key")
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)

        try:
            os.link(temp_name, _HMAC_KEY_FILENAME, src_dir_fd=directory_fd,
                    dst_dir_fd=directory_fd, follow_symlinks=False)
        except FileExistsError:
            # Another process published a complete, fsynced key atomically.
            pass
        except OSError as exc:
            raise RuntimeError("Atomic HMAC key publication failed") from exc
        finally:
            try:
                os.unlink(temp_name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise RuntimeError("Unable to remove temporary HMAC key") from exc
            temp_name = None

        try:
            os.fsync(directory_fd)
        except OSError as exc:
            raise RuntimeError("Unable to fsync HMAC key directory") from exc
        published = _read_hmac_key_at(directory_fd)
        if published is None:
            raise RuntimeError("HMAC key publication did not create the canonical key")
        return published
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name, dir_fd=directory_fd)
            except OSError:
                pass
        os.close(directory_fd)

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
