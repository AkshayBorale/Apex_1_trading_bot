"""Safety audit: offline only, no execution, protected files untouched."""
from __future__ import annotations

import hashlib
import re
from datetime import timedelta
from pathlib import Path

import pytest

from app.config import (
    LOSS_STREAK_BREAKER,
    MAX_CONCURRENT_POSITIONS,
    MAX_DAILY_DRAWDOWN,
    MAX_DAILY_TRADES,
    RISK_FIXED_PERCENT,
    SPREAD_SL_GUARD_RATIO,
)
from app.market_data.models import CandleStatus
from app.strategy.config import CAPITAL_PROTECTION

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "app" / "strategy"

FORBIDDEN_TOKENS = (
    "MetaTrader5", "import mt5", "OrderSend", "order_send", "WebRequest",
    "requests.", "urllib", "http.client", "socket", "subprocess", "paramiko",
    "wine", "systemctl", "XM_Agent_Bridge", "magic=1001",
)

PROTECTED_HASHES = {
    "app/config.py": "8929545b5a856dac8b3c87e0bb7c4627a9036d6daace75ffc1dbc1f112c944db",
    "app/models.py": "c52d062805c0acafea68aa659bafc114a1c6801fc7f17b307be06405d8f5c9d2",
    "app/db.py": "dd736483106f3efbd511a4e89bf26927dea39f163be4aa42e2cbf3fbd3d6bd7c",
    "app/risk_engine.py": "990d240df07f0e84743d391f4f7437ceaac735639a323dde5e135b67ebf3b550",
    "app/symbol_validator.py": "2b04d70f384fe1be6dfc81360b3f06260aabc8219282f59300084a78f0d71089",
    "app/market_data/__init__.py": "5fd5c81a44318bd5101efebee2cfacccf2a7984abfdcdf598bdcea312c242f05",
    "app/market_data/clock.py": "44a9bfac3ff12e790a5350fd711716057d28d672b600ba7380ed09d311d7a45a",
    "app/market_data/config.py": "e97e24cc29d78c7334136ac8e5731e86344623c9decc1449a19538c65ca79c87",
    "app/market_data/engine.py": "1564cf5bada388d113f43cae04507c8b6f20e1c5f9dbcf63d271b0c1bd906648",
    "app/market_data/models.py": "ae3dc40e1bc112514c4e03d5c2a7efc4f898cfe044a7888d9cebb4c90182bf14",
    "app/market_data/providers.py": "177573aeffbdd77abd31cf0952f4fb7a74020df382574f79b5dd0d6c0c94aae4",
    "app/market_data/repository.py": "2fe027ca9ae4131e0964a812a31477ada104dc721af58063da234068727f1d78",
    "app/market_data/validation.py": "f89071695468302c230970800da4cb691509633bf0987f0d5b876e85a735b522",
    "app/strategy/replay.py": "9d053b8d947e3a5f49aa24de7189f17935def663f1d146c48734132040b6b21a",
}


def strategy_sources():
    return sorted(path for path in PACKAGE.rglob("*.py"))


def test_no_broker_or_execution_code_in_the_strategy_package():
    offenders = []
    for path in strategy_sources():
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_TOKENS:
            if token in text:
                offenders.append(f"{path.relative_to(ROOT)}: {token}")
    assert not offenders, offenders


def test_no_system_clock_reads():
    pattern = re.compile(r"datetime\.(now|utcnow)\(|time\.time\(")
    offenders = [str(path.relative_to(ROOT)) for path in strategy_sources()
                 if pattern.search(path.read_text(encoding="utf-8"))]
    assert not offenders, offenders


def test_no_environment_or_network_imports():
    pattern = re.compile(r"^\s*(import|from)\s+(os|sys|requests|urllib|socket|http|asyncio)\b",
                         re.MULTILINE)
    offenders = [str(path.relative_to(ROOT)) for path in strategy_sources()
                 if pattern.search(path.read_text(encoding="utf-8"))]
    assert not offenders, offenders


def test_capital_protection_is_mirrored_exactly_not_redefined():
    assert CAPITAL_PROTECTION["risk_fixed_percent"] == RISK_FIXED_PERCENT == 0.5
    assert CAPITAL_PROTECTION["max_daily_drawdown"] == MAX_DAILY_DRAWDOWN == 2.0
    assert CAPITAL_PROTECTION["max_concurrent_positions"] == MAX_CONCURRENT_POSITIONS == 1
    assert CAPITAL_PROTECTION["max_daily_trades"] == MAX_DAILY_TRADES == 5
    assert CAPITAL_PROTECTION["loss_streak_breaker"] == LOSS_STREAK_BREAKER == 3
    assert CAPITAL_PROTECTION["spread_sl_guard_ratio"] == SPREAD_SL_GUARD_RATIO == 0.20


def test_capital_protection_cannot_be_mutated_by_strategy_config():
    from app.strategy.config import StrategyConfig
    with pytest.raises(ValueError):
        StrategyConfig(max_concurrent_positions=5)


def test_only_completed_candles_are_ever_evaluated():
    from app.strategy.market_adapter import MarketDataAdapterError, build_context
    from app.market_data.models import MarketCandle
    from tests.strategy.support import candle, make_snapshot, DEFAULT_END
    from app.strategy.models import MarketSeries

    incomplete = MarketCandle(
        symbol="XAUUSD", timeframe="M1", open=Decimal("2000"), high=Decimal("2001"),
        low=Decimal("1999"), close=Decimal("2000.5"), start_time=DEFAULT_END,
        end_time=DEFAULT_END + timedelta(minutes=1), source="SYNTHETIC",
        status=CandleStatus.INCOMPLETE,
        volume=Decimal("10"), price_basis="MID", source_provenance=("SYNTHETIC",),
    )
    with pytest.raises(ValueError):
        MarketSeries("XAUUSD", "M1", (incomplete,), DEFAULT_END)


@pytest.mark.parametrize("relative,expected", sorted(PROTECTED_HASHES.items()))
def test_protected_files_are_byte_identical(relative, expected):
    target = ROOT / relative
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    assert digest == expected, f"{relative} was modified"


from decimal import Decimal  # noqa: E402  (used by the incomplete-candle test)
