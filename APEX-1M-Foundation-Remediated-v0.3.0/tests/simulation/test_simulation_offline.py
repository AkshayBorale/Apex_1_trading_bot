from __future__ import annotations

import hashlib
from decimal import Decimal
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
from app.simulation.models import SimulationConfig
from tools.trade_simulation_audit import audit, main

ROOT = Path(__file__).resolve().parents[2]
SIMULATION = ROOT / "app" / "simulation"

PROTECTED_HASHES = {
    "app/config.py": "8929545b5a856dac8b3c87e0bb7c4627a9036d6daace75ffc1dbc1f112c944db",
    "app/models.py": "c52d062805c0acafea68aa659bafc114a1c6801fc7f17b307be06405d8f5c9d2",
    "app/db.py": "dd736483106f3efbd511a4e89bf26927dea39f163be4aa42e2cbf3fbd3d6bd7c",
    "app/risk_engine.py": "990d240df07f0e84743d391f4f7437ceaac735639a323dde5e135b67ebf3b550",
    "app/symbol_validator.py": "2b04d70f384fe1be6dfc81360b3f06260aabc8219282f59300084a78f0d71089",
    "app/market_data/__init__.py": "5fd5c81a44318bd5101efebee2cfacccf2a7984abfdcdf598bdcea312c242f05",
    "app/market_data/clock.py": "f81ea613accd7683ee00f200d02bfa9bc85246ec6a7f35167ad8ec48d33289cf",
    "app/market_data/config.py": "e97e24cc29d78c7334136ac8e5731e86344623c9decc1449a19538c65ca79c87",
    "app/market_data/engine.py": "4af537c639a6a3bf1fbe27977306d9ef615bfe78bcbbcb0b5d4ad06e6eadf2db",
    "app/market_data/models.py": "ae3dc40e1bc112514c4e03d5c2a7efc4f898cfe044a7888d9cebb4c90182bf14",
    "app/market_data/providers.py": "177573aeffbdd77abd31cf0952f4fb7a74020df382574f79b5dd0d6c0c94aae4",
    "app/market_data/repository.py": "2fe027ca9ae4131e0964a812a31477ada104dc721af58063da234068727f1d78",
    "app/market_data/validation.py": "f89071695468302c230970800da4cb691509633bf0987f0d5b876e85a735b522",
    "app/strategy/replay.py": "9d053b8d947e3a5f49aa24de7189f17935def663f1d146c48734132040b6b21a",
}


def test_simulation_sources_pass_the_offline_audit():
    assert audit(SIMULATION) == []


def test_audit_detects_forbidden_import_clock_and_token(tmp_path):
    (tmp_path / "bad.py").write_text(
        "import socket\nfrom datetime import datetime\n"
        "def f():\n    return datetime.now()\n"
        "TOKEN = 'OrderSend'\n", encoding="utf-8")
    problems = audit(tmp_path)
    assert any("FORBIDDEN_IMPORT" in item for item in problems)
    assert any("SYSTEM_CLOCK_READ" in item for item in problems)
    assert any("FORBIDDEN_TOKEN" in item for item in problems)


def test_audit_cli_exit_codes(tmp_path, capsys):
    assert main(["--root", str(SIMULATION)]) == 0
    assert "PASS" in capsys.readouterr().out
    (tmp_path / "bad.py").write_text("import requests\n", encoding="utf-8")
    assert main(["--root", str(tmp_path)]) == 1
    assert "FAIL" in capsys.readouterr().out
    assert main(["--root", str(tmp_path / "missing")]) == 1


def test_protected_files_are_byte_identical():
    for relative, expected in PROTECTED_HASHES.items():
        digest = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
        assert digest == expected, f"{relative} changed"


def test_protected_limits_are_unchanged_and_cannot_be_weakened():
    assert RISK_FIXED_PERCENT == 0.5
    assert MAX_DAILY_DRAWDOWN == 2.0
    assert MAX_CONCURRENT_POSITIONS == 1
    assert MAX_DAILY_TRADES == 5
    assert LOSS_STREAK_BREAKER == 3
    assert SPREAD_SL_GUARD_RATIO == 0.20
    config = SimulationConfig()
    assert config.risk_fraction == Decimal("0.005")
    assert config.drawdown_fraction == Decimal("0.02")
    assert config.cooldown_minutes == 30
    with pytest.raises(ValueError):
        SimulationConfig(cooldown_minutes=1)
