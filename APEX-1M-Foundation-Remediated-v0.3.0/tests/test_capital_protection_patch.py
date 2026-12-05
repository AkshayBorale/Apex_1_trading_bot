import os
import sqlite3
import sys
import pytest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.db import (ApexDB, init_db, DB_ROLE_PRODUCTION, DB_ROLE_SHADOW_SIM, insert_intent,
                    update_daily_equity_only,
                    record_closed_trade_outcome, get_daily_risk_state, record_executed_trade,
                    release_unsubmitted_reservation, _record_integrity)
from app.simulation.date_authority import (
    sim_update_daily_equity_only, TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
)
from app.config import sign_payload, verify_hmac
from app.symbol_validator import validate_symbol_properties
from app.models import TradeProposal
from app.risk_engine import evaluate_risk_proposal


@pytest.fixture(autouse=True)
def isolate_audit_key(monkeypatch, tmp_path):
    import app.config as config
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "audit_hmac.key")
    # Keep identity manifest and rollback state out of the shared real
    # ~/.config/apex-1m so tests are hermetic and never pollute custody material.
    import app.database_identity as di
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "state.json")
    import app.content_integrity as ci
    monkeypatch.setattr(ci, "_get_integrity_manifest_path", lambda: tmp_path / "content_integrity_manifest.json")
    return tmp_path


def _props(base="XAU"):
    return dict(symbol={"XAU": "XAUUSD", "BTC": "BTCUSD", "ETH": "ETHUSD"}.get(base, "XAUUSD"),
                base_currency=base, contract_size=100 if base == "XAU" else 1,
                tick_size=0.01, tick_value=1.0, point=0.01, volume_min=0.01,
                volume_step=0.01, volume_max=100, stops_level=0,
                trade_mode="FULL", currency_profit="USD")


def _seed_production_day(path, date="2026-11-24", equity=10000.0):
    """Seed a day on a PRODUCTION-classified database.

    Production date advancement is fail-closed (B-17 unresolved), so a
    production day cannot be created through the API; it is seeded directly
    for tests that drive the production risk gate against pre-existing state.
    """
    init_db(path, role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute(
            """UPDATE daily_risk_state
               SET trade_date=?, equity_at_day_start=?, max_equity_today=?,
                   min_equity_today=?, account_day_start_equity=?,
                   apex_day_start_equity=?, drawn_today=0, total_dd_today=0,
                   loss_streak=0, max_loss_streak=0, trades_today=0,
                   apex_realized_net_pnl=0, apex_floating_pnl=0,
                   cooldown_until_broker_ts=0, closed_deals_count=0
               WHERE id=1""",
            (date, equity, equity, equity, equity, equity),
        )
        # Re-establish the content-integrity baseline for the legitimately seeded
        # production day (production day-start cannot be created through the API
        # while B-17 is unresolved, so this direct seed must re-baseline integrity).
        _record_integrity(conn)
        conn.commit()
    return path


def test_broker_properties_missing_fail_closed():
    result = validate_symbol_properties("XAUUSD", None, "USD")
    assert result.valid is False
    assert "Broker-supplied symbol properties required" in result.reason


def test_symbol_validator_rejects_wrong_trade_mode_and_currency():
    p = _props(); p["trade_mode"] = "CLOSE_ONLY"
    result = validate_symbol_properties("XAUUSD", p, "USD")
    assert result.valid is False and "trade_mode must be FULL" in result.reason
    p = _props(); p["currency_profit"] = "EUR"
    result = validate_symbol_properties("XAUUSD", p, "USD")
    assert result.valid is False and "currency_profit must equal account_currency" in result.reason


def test_hmac_tamper_rejected():
    payload = {"event": "fill", "pnl": -4.5}
    signature = sign_payload(payload)
    assert verify_hmac(payload, signature) is True
    assert verify_hmac({**payload, "pnl": -4.4}, signature) is False


def test_equity_update_does_not_reset_trade_count_or_loss_streak(tmp_path):
    path = str(tmp_path / "risk.db"); init_db(path, role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only("2026-11-24", 10000, 0, False, "", path, 10000, 10000,
                             date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    record_executed_trade("2026-11-24", "ex1", "tr1", path,
                          expected_role=DB_ROLE_SHADOW_SIM)
    record_closed_trade_outcome("2026-11-24", "d1", "tr1", -1.0, 1000, True, path,
                                expected_role=DB_ROLE_SHADOW_SIM)
    # A same-day equity update through the API must not reset counters already
    # persisted by trade accounting (direct SQL tampering is now integrity-rejected).
    sim_update_daily_equity_only("2026-11-24", 9900, -10, False, "", path,
                                 account_day_start_equity=10000, apex_day_start_equity=10000)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_SHADOW_SIM)
    assert state["trades_today"] == 1
    assert state["loss_streak"] == 1


def test_closed_trade_outcome_updates_count_streak_and_cooldown_atomically(tmp_path):
    path = str(tmp_path / "risk.db"); init_db(path, role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only("2026-11-24", 10000, 0, False, "", path, 10000, 10000,
                             date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    record_executed_trade("2026-11-24", "ex1", "tr1", path,
                          expected_role=DB_ROLE_SHADOW_SIM)
    record_closed_trade_outcome("2026-11-24", "d1", "tr1", -1, 1000, True, path,
                                expected_role=DB_ROLE_SHADOW_SIM)
    record_executed_trade("2026-11-24", "ex2", "tr2", path,
                          expected_role=DB_ROLE_SHADOW_SIM)
    record_closed_trade_outcome("2026-11-24", "d2", "tr2", -1, 1100, True, path,
                                expected_role=DB_ROLE_SHADOW_SIM)
    record_executed_trade("2026-11-24", "ex3", "tr3", path,
                          expected_role=DB_ROLE_SHADOW_SIM)
    result = record_closed_trade_outcome("2026-11-24", "d3", "tr3", -1, 1200, True, path,
                                         expected_role=DB_ROLE_SHADOW_SIM)
    state = result["state"]
    assert state["trades_today"] == 3
    assert state["loss_streak"] == 3
    assert state["cooldown_until_broker_ts"] == 3000
    assert state["apex_realized_net_pnl"] == -3


def test_concurrent_duplicate_intent_insert_is_idempotent(tmp_path):
    path = str(tmp_path / "intents.db"); init_db(path, role=DB_ROLE_SHADOW_SIM)
    def insert_one(_):
        with ApexDB(path) as conn:
            return insert_intent(conn, "same-id", "XAUUSD", "BUY", .01, 1990, 2020, 2000, {"x": 1},
                                 expected_role=DB_ROLE_SHADOW_SIM)
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(insert_one, range(16)))
    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 15


def test_risk_engine_rejects_missing_daily_state_and_missing_broker_inputs(tmp_path):
    proposal = TradeProposal("XAUUSD", "BUY", 2000, 1990, 2020, .01, "intent", "test", 1)
    decision = evaluate_risk_proposal(proposal, 10000, .1, [], [], "RETAIL_HEDGING", 0, 0, 0,
                                      str(tmp_path / "missing.db"),
                                      position_snapshot_ts=1000,
                                      account_snapshot_ts=1000)
    assert decision.approved is False
    assert "broker_trade_date" in decision.reason


def test_risk_engine_blocks_account_drawdown_from_persisted_state(tmp_path):
    path = _seed_production_day(str(tmp_path / "risk.db"), date="2026-11-24", equity=10000.0)
    proposal = TradeProposal("XAUUSD", "BUY", 2000, 1990, 2020, .01, "intent", "test", 1)
    decision = evaluate_risk_proposal(proposal, 9750, .1, [], [], "RETAIL_HEDGING", 0, 0, 0,
        path, broker_trade_date="2026-11-24", broker_properties=_props(), apex_floating_pnl=0,
        commission_per_lot_rt=0, expected_slippage_distance=0, swap_cost_per_lot_rt=0, fees_per_lot_rt=0, broker_ts=1000, account_currency="USD",
        account_day_start_equity=10000, apex_day_start_equity=10000,
        tick_broker_ts=999, completed_m1_bar_broker_ts=990,
        position_snapshot_ts=999, account_snapshot_ts=999, account_trade_mode="DEMO", stop_distance=10)
    assert decision.approved is False
    assert "account-wide daily drawdown lock >= 2.0%" in decision.reason


def test_risk_engine_blocks_apex_isolated_drawdown_and_persists_lock(tmp_path):
    path = _seed_production_day(str(tmp_path / "risk.db"), date="2026-11-24", equity=10000.0)
    proposal = TradeProposal("XAUUSD", "BUY", 2000, 1990, 2020, .01, "intent", "test", 1)
    decision = evaluate_risk_proposal(proposal, 10000, .1, [], [], "RETAIL_HEDGING", 0, 0, 0,
        path, broker_trade_date="2026-11-24", broker_properties=_props(), apex_floating_pnl=-200,
        commission_per_lot_rt=0, expected_slippage_distance=0, swap_cost_per_lot_rt=0, fees_per_lot_rt=0, broker_ts=1000, account_currency="USD",
        account_day_start_equity=10000, apex_day_start_equity=10000,
        tick_broker_ts=999, completed_m1_bar_broker_ts=990,
        position_snapshot_ts=999, account_snapshot_ts=999, account_trade_mode="DEMO", stop_distance=10)
    assert decision.approved is False
    assert "APEX-isolated daily drawdown lock >= 2.0%" in decision.reason
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_PRODUCTION)
    assert state["locked"] == 1
    assert "APEX-isolated" in state["lock_reason"]


def test_stop_based_position_size_accepts_exact_safe_lot_and_rejects_oversize(tmp_path):
    path = _seed_production_day(str(tmp_path / "risk.db"), date="2026-11-24", equity=10000.0)
    safe = TradeProposal("XAUUSD", "BUY", 2000, 1990, 2020, .05, "safe", "test", 1)
    args = dict(account_equity=10000, current_spread=0.0, apex_positions=[], foreign_positions=[],
        account_margin_mode="RETAIL_HEDGING", loss_streak=0, last_loss_ts=0, trades_today=0,
        db_path=path, broker_trade_date="2026-11-24", broker_properties=_props(), account_currency="USD",
        apex_floating_pnl=0, commission_per_lot_rt=0, expected_slippage_distance=0, swap_cost_per_lot_rt=0, fees_per_lot_rt=0, account_day_start_equity=10000,
        apex_day_start_equity=10000, broker_ts=1000, tick_broker_ts=999,
        completed_m1_bar_broker_ts=990, position_snapshot_ts=999, account_snapshot_ts=999,
        account_trade_mode="DEMO", stop_distance=10)
    approved = evaluate_risk_proposal(safe, **args)
    assert approved.approved is True
    assert release_unsubmitted_reservation("safe", path, expected_role=DB_ROLE_PRODUCTION)
    oversized = TradeProposal("XAUUSD", "BUY", 2000, 1990, 2020, .06, "large", "test", 1)
    rejected = evaluate_risk_proposal(oversized, **args)
    assert rejected.approved is False
    assert "proposed volume exceeds broker-step-aligned 0.5% maximum" in rejected.reason


def test_executed_trade_counter_enforces_five_trade_daily_limit(tmp_path):
    path = str(tmp_path / "risk.db"); init_db(path, role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only("2026-11-24", 10000, 0, False, "", path, 10000, 10000,
                             date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    for i in range(5):
        record_executed_trade("2026-11-24", f"execution-{i}", f"trade-{i}", path,
                              expected_role=DB_ROLE_SHADOW_SIM)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_SHADOW_SIM)
    assert state["trades_today"] == 5
    import pytest
    with pytest.raises(RuntimeError, match="five-executed-trade cap reached"):
        record_executed_trade("2026-11-24", "execution-over", "trade-over", path,
                              expected_role=DB_ROLE_SHADOW_SIM)
