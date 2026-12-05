"""SIM-02 — the operational Foundation gate and database stay untouched."""
from __future__ import annotations

import hashlib
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

import app.config as config
from app.db import ApexDB, DB_ROLE_SHADOW_SIM, init_db, log_audit_event
from app.simulation.date_authority import (
    sim_update_daily_equity_only, TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
)
from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin
from app.simulation.models import CostSchedule
from app.simulation.risk import FoundationRiskGate, OperationalRiskGateForbidden
from app.simulation.reporting import summarize
from tests.simulation.support import approval, default_metadata, make_signal, mid_bar
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")
TABLES = ("broker_audit_log", "position_reservations", "order_intents",
          "daily_risk_state")


@pytest.fixture()
def foundation_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "audit.key")
    import app.database_identity as di
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "database_identity_manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "database_identity_state.json")
    import app.content_integrity as ci
    monkeypatch.setattr(ci, "_get_integrity_manifest_path", lambda: tmp_path / "content_integrity_manifest.json")
    path = str(tmp_path / "foundation.db")
    init_db(path, role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only("2026-01-06", 10000, 0, False, "", path, 10000, 10000,
                                 date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    with ApexDB(path) as conn:
        log_audit_event(conn, "RISK_APPROVED", "XAUUSD", None, "SUCCESS",
                        "pre-existing operational row", intent_id="SIG_OPERATIONAL",
                        expected_role=DB_ROLE_SHADOW_SIM)
    return path


def snapshot(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    with ApexDB(path) as conn:
        counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in TABLES}
        state = conn.execute(
            "SELECT trade_date, account_day_start_equity, apex_realized_net_pnl, locked "
            "FROM daily_risk_state ORDER BY trade_date").fetchall()
    return digest, counts, state


def test_operational_gate_is_disabled_and_fails_closed():
    with pytest.raises(OperationalRiskGateForbidden):
        FoundationRiskGate(db_path="operational.db", broker_trade_date="2026-01-06")
    with pytest.raises(OperationalRiskGateForbidden):
        FoundationRiskGate()


def test_simulation_does_not_create_update_or_reserve_foundation_rows(
        foundation_db, monkeypatch):
    # Any call into the operational risk engine is a hard failure.
    import app.risk_engine as risk_engine

    def forbidden(*_args, **_kwargs):
        raise AssertionError("simulation called the operational risk engine")

    monkeypatch.setattr(risk_engine, "evaluate_risk_proposal", forbidden)
    before = snapshot(foundation_db)

    signal = make_signal()
    bars = (mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
            mid_bar("XAUUSD", START, D("2000"), D("2021"), D("1999"), D("2020")))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, origin=ApprovalOrigin.OPERATIONAL_FOUNDATION)},
        D("10000"), ZERO_COST,
    )
    assert len(result.trades) == 1
    assert snapshot(foundation_db) == before


def test_rejected_and_duplicate_signals_also_leave_the_database_untouched(foundation_db):
    before = snapshot(foundation_db)
    signal = make_signal()
    result = TradeSimulationEngine().run(
        [signal, signal], {"XAUUSD": (
            mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
            mid_bar("XAUUSD", START, D("2000"), D("2000"), D("2000"), D("2000")),
        )}, {"XAUUSD": default_metadata()}, {}, D("10000"), ZERO_COST,
    )
    assert result.trades == ()
    assert result.rejections
    assert snapshot(foundation_db) == before


def test_simulation_module_has_no_risk_engine_or_database_dependency():
    root = Path(__file__).resolve().parents[2] / "app" / "simulation"
    for path in root.glob("*.py"):
        if path.name == "date_authority.py":
            # date_authority.py is the intentional bridge: it imports the shared
            # core from app.db to expose the isolated sim_update_daily_equity_only.
            continue
        text = path.read_text(encoding="utf-8")
        assert "risk_engine" not in text, f"{path.name} references the risk engine"
        assert "app.db" not in text and "from ..db" not in text


def test_approval_origin_is_recorded_and_distinguished():
    research = make_signal()
    operational = make_signal(evaluation=DEFAULT_END + timedelta(minutes=10),
                              entry=D("2000"), stop=D("1990"), target=D("2020"))
    bars = (
        mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar("XAUUSD", START, D("2000"), D("2020.5"), D("1999"), D("2020")),
        mid_bar("XAUUSD", DEFAULT_END + timedelta(minutes=10), D("2000"), D("2000"),
                D("2000"), D("2000")),
        mid_bar("XAUUSD", DEFAULT_END + timedelta(minutes=11), D("2000"), D("2020.5"),
                D("1999"), D("2020")),
    )
    result = TradeSimulationEngine().run(
        [research, operational], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {research.signal_id: approval(research, origin=ApprovalOrigin.RESEARCH_SYNTHETIC),
         operational.signal_id: approval(operational, equity=D("10020"),
                                         origin=ApprovalOrigin.OPERATIONAL_FOUNDATION)},
        D("10000"), ZERO_COST,
    )
    origins = {item.signal_id: item.approval_origin for item in result.trades}
    assert origins[research.signal_id] == "RESEARCH_SYNTHETIC"
    assert origins[operational.signal_id] == "OPERATIONAL_FOUNDATION"
    assert summarize(result)["approval_origins"] == {
        "OPERATIONAL_FOUNDATION": 1, "RESEARCH_SYNTHETIC": 1}
