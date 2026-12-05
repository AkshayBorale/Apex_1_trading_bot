import math
import sqlite3
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.config import ExecutionMode, get_execution_mode
from app.db import (ApexDB, init_db, DB_ROLE_PRODUCTION, DB_ROLE_SHADOW_SIM,
                    _record_integrity,
                    update_daily_risk_state,
                    record_executed_trade, record_closed_trade_outcome, get_daily_risk_state,
                    release_unsubmitted_reservation, reserve_apex_position,
                    transition_position_reservation, log_audit_event, verify_audit_log,
                    reconcile_on_restart)
from app.simulation.date_authority import (
    sim_update_daily_equity_only, TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
)
from app.models import TradeProposal, ForeignPosition
from app.risk_engine import evaluate_risk_proposal
from app.symbol_validator import validate_symbol_properties


@pytest.fixture(autouse=True)
def isolate_audit_key(monkeypatch, tmp_path):
    import app.config as config
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "audit_hmac.key")
    import app.database_identity as di
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "state.json")
    import app.content_integrity as ci
    monkeypatch.setattr(ci, "_get_integrity_manifest_path", lambda: tmp_path / "content_integrity_manifest.json")


def props(**overrides):
    data = dict(symbol="XAUUSD", base_currency="XAU", contract_size=100, tick_size=.01, tick_value=1,
                point=.01, volume_min=.01, volume_step=.01, volume_max=100,
                stops_level=0, trade_mode="FULL", currency_profit="USD")
    data.update(overrides)
    return data


def init_day(path, date="2026-11-24"):
    """Seed a PRODUCTION-classified day.

    Production date advancement is fail-closed (B-17 unresolved), so the day
    is seeded directly rather than through the API. `evaluate_risk_proposal`
    (Finding A) now requires a PRODUCTION database, so risk-gate tests seed
    production state here. Tests that need SHADOW_SIM state seed it directly.
    """
    _seed_production_day(path, date)


def _seed_production_day(path, date="2026-11-24", equity=10000.0, locked=False, reason=""):
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        conn.execute(
            """UPDATE daily_risk_state
               SET trade_date=?, equity_at_day_start=?, max_equity_today=?,
                   min_equity_today=?, account_day_start_equity=?,
                   apex_day_start_equity=?, locked=?, lock_reason=?,
                   drawn_today=0, total_dd_today=0, loss_streak=0,
                   max_loss_streak=0, trades_today=0, apex_realized_net_pnl=0,
                   apex_floating_pnl=0, cooldown_until_broker_ts=0,
                   closed_deals_count=0
               WHERE id=1""",
            (date, equity, equity, equity, equity, equity, int(locked), reason),
        )
        _record_integrity(conn)
        conn.commit()


def _seed_shadowsim_day(path, date="2026-11-24"):
    init_db(str(path), role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(
        date, 10000, 0, False, "", str(path), 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )


def valid_args(path, **overrides):
    values = dict(account_equity=10000, current_spread=0.0, apex_positions=[], foreign_positions=[],
                  account_margin_mode="RETAIL_HEDGING", db_path=str(path),
                  broker_trade_date="2026-11-24", broker_properties=props(), account_currency="USD",
                  apex_floating_pnl=0, commission_per_lot_rt=0, expected_slippage_distance=0, swap_cost_per_lot_rt=0, fees_per_lot_rt=0, account_day_start_equity=10000,
                  apex_day_start_equity=10000, broker_ts=1000, tick_broker_ts=999,
                  completed_m1_bar_broker_ts=990, position_snapshot_ts=999,
                  account_snapshot_ts=999, account_trade_mode="DEMO", stop_distance=10)
    values.update(overrides)
    return values


def proposal(volume=.05):
    return TradeProposal("XAUUSD", "BUY", 2000, 1990, 2020, volume, "test-intent", "test", 100)


def test_legacy_generic_state_update_is_disabled(tmp_path):
    init_day(tmp_path / "risk.db")
    with ApexDB(str(tmp_path / "risk.db")) as conn:
        with pytest.raises(NotImplementedError):
            update_daily_risk_state(conn, 0, 0, 10000, 0, 0, 0, "2026-11-24")


def test_deal_processing_is_idempotent_and_partial_closes_aggregate(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    record_executed_trade("2026-11-24", "exec-1", "trade-1", str(path), expected_role=DB_ROLE_PRODUCTION)
    first = record_closed_trade_outcome("2026-11-24", "deal-1", "trade-1", -1.25, 1000, False, str(path), expected_role=DB_ROLE_PRODUCTION)
    assert first["duplicate"] is False
    duplicate = record_closed_trade_outcome("2026-11-24", "deal-1", "trade-1", -1.25, 1000, False, str(path), expected_role=DB_ROLE_PRODUCTION)
    assert duplicate["duplicate"] is True
    with pytest.raises(RuntimeError, match="conflicting broker deal data"):
        record_closed_trade_outcome("2026-11-24", "deal-1", "trade-1", -99, 1000, False, str(path), expected_role=DB_ROLE_PRODUCTION)
    final = record_closed_trade_outcome("2026-11-24", "deal-2", "trade-1", -.75, 1010, True, str(path), expected_role=DB_ROLE_PRODUCTION)
    state = final["state"]
    assert state["apex_realized_net_pnl"] == -2.0
    assert state["loss_streak"] == 1
    assert state["closed_deals_count"] == 2
    with pytest.raises(RuntimeError, match="already complete"):
        record_closed_trade_outcome("2026-11-24", "deal-3", "trade-1", -1, 1020, False, str(path), expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        state2 = get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_PRODUCTION)
    assert state2["apex_realized_net_pnl"] == -2.0


def test_breakeven_and_profit_reset_consecutive_loss_streak(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    record_executed_trade("2026-11-24", "e1", "t1", str(path), expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome("2026-11-24", "d1", "t1", -1, 1000, True, str(path), expected_role=DB_ROLE_PRODUCTION)
    record_executed_trade("2026-11-24", "e2", "t2", str(path), expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome("2026-11-24", "d2", "t2", 0, 1010, True, str(path), expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        assert get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_PRODUCTION)["loss_streak"] == 0


def test_loss_loss_partial_close_breakeven_resets_consecutive_sequence(tmp_path):
    path = tmp_path / "streak.db"
    init_day(path)
    for index, pnl in enumerate((-1.0, -2.0), 1):
        record_executed_trade("2026-11-24", f"exec-{index}", f"trade-{index}", str(path), expected_role=DB_ROLE_PRODUCTION)
        record_closed_trade_outcome("2026-11-24", f"deal-{index}", f"trade-{index}", pnl,
                                    1000 + index, True, str(path), expected_role=DB_ROLE_PRODUCTION)
    record_executed_trade("2026-11-24", "exec-3", "trade-3", str(path), expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome("2026-11-24", "deal-3a", "trade-3", -1.0, 1004, False, str(path), expected_role=DB_ROLE_PRODUCTION)
    outcome = record_closed_trade_outcome("2026-11-24", "deal-3b", "trade-3", 1.0, 1005, True, str(path), expected_role=DB_ROLE_PRODUCTION)
    assert outcome["state"]["loss_streak"] == 0
    record_executed_trade("2026-11-24", "e3", "t3", str(path), expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome("2026-11-24", "d3", "t3", 2, 1020, True, str(path), expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        assert get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_PRODUCTION)["loss_streak"] == 0


def test_execution_idempotency_and_five_trade_limit(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    assert record_executed_trade("2026-11-24", "e1", "t1", str(path), expected_role=DB_ROLE_PRODUCTION) == 1
    assert record_executed_trade("2026-11-24", "e1", "t1", str(path), expected_role=DB_ROLE_PRODUCTION) == 1
    # A second partial fill ID for the same logical trade is recorded but not recounted.
    assert record_executed_trade("2026-11-24", "e1-partial-2", "t1", str(path), expected_role=DB_ROLE_PRODUCTION) == 1
    assert record_executed_trade("2026-11-24", "e2", "t2", str(path), expected_role=DB_ROLE_PRODUCTION) == 2
    for i in range(3, 6):
        record_executed_trade("2026-11-24", f"e{i}", f"t{i}", str(path), expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(RuntimeError, match="five-executed-trade cap"):
        record_executed_trade("2026-11-24", "e6", "t6", str(path), expected_role=DB_ROLE_PRODUCTION)


def test_broker_date_rollover_resets_daily_counters_only_on_explicit_date(tmp_path):
    path = tmp_path / "risk.db"
    _seed_shadowsim_day(path)
    record_executed_trade("2026-11-24", "e1", "t1", str(path), expected_role=DB_ROLE_SHADOW_SIM)
    record_closed_trade_outcome("2026-11-24", "d1", "t1", -1, 1000, True, str(path), expected_role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only("2026-11-25", 9900, 0, False, "", str(path), 9900, 9900,
                             date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    with ApexDB(str(path)) as conn:
        state = get_daily_risk_state(conn, "2026-11-25", expected_role=DB_ROLE_SHADOW_SIM)
    assert state["trades_today"] == 0
    assert state["loss_streak"] == 1
    assert state["apex_realized_net_pnl"] == 0


def test_loss_streak_and_cooldown_survive_broker_day_rollover(tmp_path):
    path = tmp_path / "cooldown-rollover.db"
    # Seed a PRODUCTION day directly carrying a 3-loss streak and active cooldown
    # (production rollover is fail-closed, so state is established explicitly).
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    cooldown_until = 3000.0 + 1800.0
    with ApexDB(str(path)) as conn:
        conn.execute(
            """UPDATE daily_risk_state
               SET trade_date=?, equity_at_day_start=10000, max_equity_today=10000,
                   min_equity_today=10000, account_day_start_equity=10000,
                   apex_day_start_equity=10000, locked=0, lock_reason='',
                   drawn_today=0, total_dd_today=0, loss_streak=3,
                   max_loss_streak=3, trades_today=3, apex_realized_net_pnl=-3,
                   apex_floating_pnl=0, cooldown_until_broker_ts=?,
                   closed_deals_count=3
               WHERE id=1""",
            ("2026-11-25", cooldown_until),
        )
        _record_integrity(conn)
        conn.commit()
    args = valid_args(path, broker_trade_date="2026-11-25", broker_ts=3000,
                      tick_broker_ts=2999, completed_m1_bar_broker_ts=2990,
                      position_snapshot_ts=2999, account_snapshot_ts=2999)
    decision = evaluate_risk_proposal(proposal(), **args)
    assert not decision.approved and "3-loss cooldown active" in decision.reason


def test_broker_date_rollback_and_malformed_date_fail_without_resetting_lock(tmp_path):
    path = tmp_path / "date-lock.db"
    _seed_shadowsim_day(path)
    sim_update_daily_equity_only("2026-11-24", 9700, -10, True, "sticky lock", str(path))
    with ApexDB(str(path)) as conn:
        before = dict(conn.execute("SELECT * FROM daily_risk_state WHERE id=1").fetchone())
    for bad_date in ("2026-11-23", "2026-11-24x", True, None):
        with pytest.raises(ValueError):
            sim_update_daily_equity_only(
                bad_date, 10000, 0, False, "", str(path), 10000, 10000,
                date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
            )
    with ApexDB(str(path)) as conn:
        after = dict(conn.execute("SELECT * FROM daily_risk_state WHERE id=1").fetchone())
    assert after == before


def test_loss_profit_loss_breaks_streak_instead_of_accumulating(tmp_path):
    path = tmp_path / "loss-profit-loss.db"
    init_day(path)
    results = []
    for index, pnl in enumerate((-1.0, 2.0, -3.0), 1):
        record_executed_trade("2026-11-24", f"exec-{index}", f"trade-{index}", str(path), expected_role=DB_ROLE_PRODUCTION)
        results.append(record_closed_trade_outcome("2026-11-24", f"deal-{index}", f"trade-{index}",
            pnl, 2000 + index, True, str(path), expected_role=DB_ROLE_PRODUCTION))
    assert results[-1]["state"]["loss_streak"] == 1
    assert results[-1]["state"]["cooldown_until_broker_ts"] == 0


def test_symbol_validation_rejects_nonfinite_and_currency_mismatch():
    for value in (float("nan"), float("inf"), 0, -1):
        result = validate_symbol_properties("XAUUSD", props(tick_value=value), "USD")
        assert result.valid is False
    assert validate_symbol_properties("XAUUSD", props(currency_profit="EUR"), "USD").valid is False
    assert validate_symbol_properties("XAUUSD", props(trade_mode="CLOSE_ONLY"), "USD").valid is False
    assert validate_symbol_properties("XAUUSD", props(), None).valid is False


@pytest.mark.parametrize("expected_base", [True, 1, "", "   "])
def test_symbol_validator_rejects_malformed_expected_base_without_exception(expected_base):
    result = validate_symbol_properties("XAUUSD", props(), "USD", expected_base)
    assert not result.valid
    assert "expected_base_currency" in result.reason


def test_risk_gate_requires_complete_context_and_blocks_future_snapshots(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    args = valid_args(path)
    args.pop("tick_broker_ts")
    decision = evaluate_risk_proposal(proposal(), **args)
    assert decision.approved is False
    assert "tick_broker_ts" in decision.reason
    args = valid_args(path, tick_broker_ts=1001)
    decision = evaluate_risk_proposal(proposal(), **args)
    assert decision.approved is False
    assert "future-dated" in decision.reason


def test_risk_gate_approves_only_valid_context_and_blocks_real(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    approved = evaluate_risk_proposal(proposal(), **valid_args(path))
    assert approved.approved is True
    blocked = evaluate_risk_proposal(proposal(), **valid_args(path, account_trade_mode="REAL"))
    assert blocked.approved is False
    assert "REAL account" in blocked.reason


def test_netting_rejects_manual_magic_zero_and_baseline_magic_1001(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    for magic in (0, 1001):
        foreign = ForeignPosition(ticket=magic + 1, symbol="XAUUSD", magic=magic,
                                  direction="BUY", volume=.01, open_price=2000)
        result = evaluate_risk_proposal(proposal(), **valid_args(path, account_margin_mode="RETAIL_NETTING", foreign_positions=[foreign]))
        assert result.approved is False
        assert "foreign/manual" in result.reason


def test_position_magic_boolean_rejected_as_malformed_numeric_snapshot(tmp_path):
    path = tmp_path / "magic-bool.db"
    init_day(path)
    position = ForeignPosition(ticket=1, symbol="XAUUSD", magic=True)
    decision = evaluate_risk_proposal(proposal(), **valid_args(
        path, account_margin_mode="RETAIL_NETTING", foreign_positions=[position]))
    assert not decision.approved
    assert "position magic must be an integer" in decision.reason


def test_only_strict_risk_gate_is_exported_and_paper_mode_is_blocked(monkeypatch):
    import app.risk_engine as risk_engine
    import app.db as db
    import app.symbol_validator as validator
    assert risk_engine.__all__ == ["evaluate_risk_proposal"]
    assert "update_daily_risk_state" not in db.__all__
    assert "check_min_lot_overflow" not in validator.__all__
    monkeypatch.setenv("APEX_EXECUTION_MODE", "PAPER")
    assert get_execution_mode() == ExecutionMode.LIVE_BLOCKED


def test_persisted_daily_lock_overrides_missing_market_context(tmp_path):
    path = tmp_path / "risk.db"
    _seed_production_day(path, locked=True, reason="manual persistent lock")
    # Even with incomplete unrelated context, the sticky daily lock is the first gate.
    decision = evaluate_risk_proposal(proposal(), account_equity=10000, current_spread=None,
        apex_positions=[], foreign_positions=[], account_margin_mode=None,
        broker_trade_date="2026-11-24", apex_floating_pnl=0, db_path=str(path))
    assert decision.approved is False
    assert "persistent daily drawdown lock active" in decision.reason


def test_broker_stops_level_is_enforced(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    decision = evaluate_risk_proposal(proposal(), **valid_args(path, broker_properties=props(stops_level=1100)))
    assert decision.approved is False
    assert "stops_level" in decision.reason


def test_concurrent_duplicate_closed_deal_is_processed_once(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    record_executed_trade("2026-11-24", "exec-logical", "logical-trade", str(path), expected_role=DB_ROLE_PRODUCTION)
    def close_one(_):
        return record_closed_trade_outcome("2026-11-24", "broker-deal-unique", "logical-trade", -4.25,
                                           2000, True, str(path), expected_role=DB_ROLE_PRODUCTION)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(close_one, range(16)))
    assert sum(not r["duplicate"] for r in results) == 1
    assert sum(r["duplicate"] for r in results) == 15
    with ApexDB(str(path)) as conn:
        state = get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_PRODUCTION)
    assert state["apex_realized_net_pnl"] == -4.25
    assert state["closed_deals_count"] == 1
    assert state["loss_streak"] == 1


def test_concurrent_duplicate_execution_is_counted_once(tmp_path):
    path = tmp_path / "risk.db"
    init_day(path)
    def execute_one(_):
        return record_executed_trade("2026-11-24", "same-execution", "same-trade", str(path), expected_role=DB_ROLE_PRODUCTION)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(execute_one, range(16)))
    assert set(results) == {1}
    with ApexDB(str(path)) as conn:
        state = get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_PRODUCTION)
    assert state["trades_today"] == 1


def test_orphan_close_deals_are_rejected_and_overnight_closes_book_on_close_date(tmp_path):
    path = tmp_path / "risk.db"
    _seed_shadowsim_day(path)
    with pytest.raises(RuntimeError, match="does not match a recorded executed logical trade"):
        record_closed_trade_outcome("2026-11-24", "orphan-deal", "unknown-trade", -5, 1000, True, str(path), expected_role=DB_ROLE_SHADOW_SIM)
    record_executed_trade("2026-11-24", "valid-exec", "valid-trade", str(path), expected_role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only("2026-11-25", 10000, 0, False, "", str(path), 10000, 10000,
                             date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    # A position opened on the prior broker date is still closable on the current one;
    # the realized loss is booked to the closing (current) broker date only.
    closed = record_closed_trade_outcome("2026-11-25", "overnight-close", "valid-trade", -5, 1000, True, str(path), expected_role=DB_ROLE_SHADOW_SIM)
    assert closed["duplicate"] is False
    assert closed["state"]["apex_realized_net_pnl"] == -5
    assert closed["state"]["loss_streak"] == 1
    with ApexDB(str(path)) as conn:
        row = conn.execute("SELECT broker_trade_date FROM processed_deals WHERE deal_id='overnight-close'").fetchone()
        outcome = conn.execute("SELECT opened_broker_trade_date FROM logical_trade_outcomes WHERE trade_id='valid-trade'").fetchone()
    assert row["broker_trade_date"] == "2026-11-25"
    assert outcome["opened_broker_trade_date"] == "2026-11-24"


def test_legacy_integer_deal_ledger_migrates_to_text_ids(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE daily_risk_state (id INTEGER PRIMARY KEY CHECK(id=1), trade_date TEXT NOT NULL,
        equity_at_day_start REAL NOT NULL, drawn_today REAL NOT NULL DEFAULT 0,
        total_dd_today REAL NOT NULL DEFAULT 0, max_equity_today REAL NOT NULL DEFAULT 0,
        min_equity_today REAL NOT NULL DEFAULT 0, last_update_ts REAL NOT NULL,
        loss_streak INTEGER NOT NULL DEFAULT 0, max_loss_streak INTEGER NOT NULL DEFAULT 0,
        trades_today INTEGER NOT NULL DEFAULT 0);
        INSERT INTO daily_risk_state VALUES(1,'UNINITIALIZED',0,0,0,0,0,0,0,0,0);
        CREATE TABLE processed_deals (deal_id INTEGER PRIMARY KEY, broker_trade_date TEXT NOT NULL,
        processed_ts REAL NOT NULL, net_pnl REAL NOT NULL, ticket INTEGER NOT NULL, asset TEXT NOT NULL);
        INSERT INTO processed_deals VALUES(123,'2026-11-24',100,-1,44,'XAUUSD');
    """)
    conn.commit(); conn.close()
    init_db(str(path))
    with ApexDB(str(path)) as conn:
        info = {r[1]: r[2] for r in conn.execute("PRAGMA table_info(processed_deals)")}
        row = conn.execute("SELECT deal_id,asset FROM processed_deals").fetchone()
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    assert info["deal_id"].upper() == "TEXT"
    assert row["deal_id"] == "123"
    assert row["asset"] == "XAUUSD"
    assert version == 9


def test_schema_migrations_preserve_data_and_commit_version(tmp_path):
    path = tmp_path / "versioned.db"
    init_day(path)
    with ApexDB(str(path)) as conn:
        conn.execute("INSERT INTO order_intents(intent_id,asset,direction,volume,sl,tp,entry_price,intent_data,created_ts) VALUES('keep','XAUUSD','BUY',.01,1,3,2,'{}',1)")
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
    init_db(str(path))
    with ApexDB(str(path)) as conn:
        assert conn.execute("SELECT intent_id FROM order_intents WHERE intent_id='keep'").fetchone()[0] == "keep"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        assert {r[1] for r in conn.execute("PRAGMA table_info(processed_deals)")} >= {
            "gross_pnl", "commission_pnl", "swap_pnl", "fees_pnl", "slippage_pnl"}


def test_migration_failure_rolls_back_schema_and_version(tmp_path):
    path = tmp_path / "rollback.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE daily_risk_state(id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    with pytest.raises(sqlite3.OperationalError):
        init_db(str(path))
    conn = sqlite3.connect(path)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert names == {"daily_risk_state"}
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
    conn.close()


def test_equity_refresh_preserves_realized_pnl_streak_counters_and_cooldown(tmp_path):
    path = tmp_path / "risk.db"
    _seed_shadowsim_day(path)
    record_executed_trade("2026-11-24", "ex1", "t1", str(path), expected_role=DB_ROLE_SHADOW_SIM)
    record_closed_trade_outcome("2026-11-24", "d1", "t1", -3, 1000, True, str(path), expected_role=DB_ROLE_SHADOW_SIM)
    with ApexDB(str(path)) as conn:
        conn.execute("UPDATE daily_risk_state SET max_loss_streak=2,cooldown_until_broker_ts=2800 WHERE id=1")
        _record_integrity(conn)
    sim_update_daily_equity_only("2026-11-24", 9990, -1, False, "", str(path))
    with ApexDB(str(path)) as conn:
        state = get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_SHADOW_SIM)
    assert state["trades_today"] == 1
    assert state["loss_streak"] == 1
    assert state["max_loss_streak"] == 2
    assert state["apex_realized_net_pnl"] == -3
    assert state["cooldown_until_broker_ts"] == 2800


@pytest.mark.parametrize("mutate,reason", [
    (lambda p, a: a.update(current_spread=2.1), "spread guard"),
    (lambda p, a: a["broker_properties"].update(tick_value=1000), "minimum-lot overflow"),
    (lambda p, a: (p.__setattr__("sl", 2001), a.update(stop_distance=1)), "BUY requires SL"),
    (lambda p, a: a.update(tick_broker_ts=978), "tick snapshot stale"),
    (lambda p, a: a.update(completed_m1_bar_broker_ts=900), "completed M1 bar stale"),
])
def test_strict_risk_gate_rejections(tmp_path, mutate, reason):
    path = tmp_path / "strict.db"
    init_day(path)
    p, args = proposal(), valid_args(path)
    mutate(p, args)
    decision = evaluate_risk_proposal(p, **args)
    assert not decision.approved
    assert reason in decision.reason


def test_cooldown_and_five_trade_limit_reject(tmp_path):
    path = tmp_path / "limits.db"
    init_day(path)
    with ApexDB(str(path)) as conn:
        conn.execute("UPDATE daily_risk_state SET loss_streak=3,cooldown_until_broker_ts=1100 WHERE id=1")
        _record_integrity(conn)
    decision = evaluate_risk_proposal(proposal(), **valid_args(path))
    assert not decision.approved and "3-loss cooldown active" in decision.reason
    init_day(path)
    for i in range(5):
        record_executed_trade("2026-11-24", "exec-%s" % i, "trade-%s" % i, str(path), expected_role=DB_ROLE_PRODUCTION)
    decision = evaluate_risk_proposal(proposal(), **valid_args(path))
    assert not decision.approved and "daily executed-trade cap" in decision.reason


def test_transaction_costs_and_expected_slippage_reduce_safe_size(tmp_path):
    path = tmp_path / "costs.db"
    init_day(path)
    args = valid_args(path, expected_slippage_distance=1.0,
                      swap_cost_per_lot_rt=1.0, fees_per_lot_rt=1.0)
    decision = evaluate_risk_proposal(proposal(volume=.05), **args)
    assert not decision.approved
    assert "exceeds broker-step-aligned 0.5% maximum" in decision.reason
    args = valid_args(path)
    args.pop("fees_per_lot_rt")
    decision = evaluate_risk_proposal(proposal(), **args)
    assert not decision.approved and "fees_per_lot_rt" in decision.reason


def test_validated_broker_contract_size_flows_into_risk_sizing(tmp_path):
    path = tmp_path / "contract-sizing.db"
    init_day(path)
    small_contract = props(contract_size=10.0, tick_value=0.1)
    decision = evaluate_risk_proposal(proposal(volume=.05), **valid_args(path, broker_properties=small_contract))
    assert decision.approved
    assert decision.risk_percent == pytest.approx(0.05)
    assert release_unsubmitted_reservation("test-intent", str(path), expected_role=DB_ROLE_PRODUCTION)

    larger_contract = props(contract_size=200.0, tick_value=2.0)
    decision = evaluate_risk_proposal(proposal(volume=.05), **valid_args(path, broker_properties=larger_contract))
    assert not decision.approved
    assert "exceeds broker-step-aligned 0.5% maximum" in decision.reason


@pytest.mark.parametrize("field", [
    "account_equity", "current_spread", "apex_floating_pnl", "commission_per_lot_rt",
    "expected_slippage_distance", "swap_cost_per_lot_rt", "fees_per_lot_rt",
    "account_day_start_equity", "apex_day_start_equity", "broker_ts", "tick_broker_ts",
    "completed_m1_bar_broker_ts", "position_snapshot_ts", "account_snapshot_ts", "stop_distance",
])
def test_risk_gate_rejects_boolean_numeric_context(tmp_path, field):
    path = tmp_path / "boolean-risk.db"
    init_day(path)
    args = valid_args(path)
    args[field] = True
    decision = evaluate_risk_proposal(proposal(), **args)
    assert not decision.approved
    assert "finite" in decision.reason


@pytest.mark.parametrize("field", ["entry_price", "sl", "tp", "volume"])
def test_risk_gate_rejects_boolean_proposal_numbers(tmp_path, field):
    path = tmp_path / "boolean-proposal.db"
    init_day(path)
    candidate = proposal()
    setattr(candidate, field, True)
    decision = evaluate_risk_proposal(candidate, **valid_args(path))
    assert not decision.approved
    assert "finite" in decision.reason


def test_sqlite_numeric_input_boundaries_reject_bool(tmp_path):
    from app.db import insert_intent, make_intent_id
    path = tmp_path / "boolean-db.db"
    _seed_shadowsim_day(path)
    for field in ("current_equity", "apex_floating_pnl"):
        values = dict(current_equity=10000, apex_floating_pnl=0)
        values[field] = True
        with pytest.raises(ValueError):
            sim_update_daily_equity_only("2026-11-24", values["current_equity"],
                values["apex_floating_pnl"], False, "", str(path))
    for field in ("account_day_start_equity", "apex_day_start_equity"):
        values = dict(account_day_start_equity=10000, apex_day_start_equity=10000)
        values[field] = True
        with pytest.raises(ValueError):
            sim_update_daily_equity_only("2026-11-25", 10000, 0, False, "", str(path),
                values["account_day_start_equity"], values["apex_day_start_equity"],
                date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    with ApexDB(str(path)) as conn:
        for field in ("volume", "sl", "tp", "entry_price"):
            values = dict(volume=.01, sl=1990, tp=2020, entry_price=2000)
            values[field] = True
            with pytest.raises(ValueError):
                insert_intent(conn, "intent-" + field, "XAUUSD", "BUY", values["volume"],
                    values["sl"], values["tp"], values["entry_price"], {},
                    expected_role=DB_ROLE_SHADOW_SIM)
    with pytest.raises(ValueError):
        make_intent_id("XAUUSD", "M1", True, "BUY")


@pytest.mark.parametrize("field", ["net_pnl", "broker_ts"])
def test_close_deal_numeric_inputs_reject_bool(tmp_path, field):
    path = tmp_path / "boolean-close.db"
    init_day(path)
    record_executed_trade("2026-11-24", "exec", "trade", str(path), expected_role=DB_ROLE_PRODUCTION)
    values = dict(net_pnl=-1.0, broker_ts=1000)
    values[field] = True
    with pytest.raises(ValueError):
        record_closed_trade_outcome("2026-11-24", "deal", "trade", values["net_pnl"],
            values["broker_ts"], True, str(path), expected_role=DB_ROLE_PRODUCTION)


def test_close_deal_ticket_rejects_bool(tmp_path):
    path = tmp_path / "boolean-ticket.db"
    init_day(path)
    record_executed_trade("2026-11-24", "exec", "trade", str(path), expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="ticket"):
        record_closed_trade_outcome("2026-11-24", "deal", "trade", -1, 1000, True,
                                    str(path), ticket=True, expected_role=DB_ROLE_PRODUCTION)


def test_runtime_read_rejects_missing_migration_without_schema_mutation(tmp_path):
    path = tmp_path / "migration-required.db"
    init_day(path)
    with ApexDB(str(path)) as conn:
        conn.execute("PRAGMA user_version=6")
        before = {row[1] for row in conn.execute("PRAGMA table_info(daily_risk_state)")}
        with pytest.raises(RuntimeError, match="requires migration"):
            get_daily_risk_state(conn, "2026-11-24", expected_role=DB_ROLE_PRODUCTION)
        after = {row[1] for row in conn.execute("PRAGMA table_info(daily_risk_state)")}
    assert after == before


def test_staleness_limits_cannot_be_relaxed_by_assignment_or_callers(monkeypatch):
    import app.config as config
    import app.models as models
    from app.models import InstrumentSnapshot
    with pytest.raises(AttributeError, match="immutable"):
        config.M1_BAR_STALE_AFTER_SECONDS = 9999
    with pytest.raises(TypeError):
        config._STALENESS_BY_BASE["XAU"] = 9999
    monkeypatch.setattr(models, "STALENESS_THRESHOLDS", {"XAU": 9999})
    assert models.get_staleness_threshold("XAU") == 20
    snapshot = InstrumentSnapshot("XAUUSD", "XAU", 100, .01, 1, .01, 1, .01,
        True, "USD", tick_broker_ts=60, completed_m1_bar_ts=50)
    assert snapshot.is_stale(100, max_age_seconds=9999, max_bar_age_seconds=9999)


@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_spread_is_included_in_conservative_sizing_for_both_sides(tmp_path, direction):
    path = tmp_path / f"spread-{direction}.db"
    init_day(path)
    p = TradeProposal("XAUUSD", direction, 2000, 1990 if direction == "BUY" else 2010,
                      2020 if direction == "BUY" else 1980, .05,
                      f"spread-{direction}", "test", 100)
    decision = evaluate_risk_proposal(p, **valid_args(path, current_spread=.2))
    assert not decision.approved
    assert "0.5% maximum" in decision.reason


def test_nonzero_volume_min_is_anchor_for_broker_step_grid(tmp_path):
    path = tmp_path / "offset-volume.db"
    init_day(path)
    metadata = props(volume_min=.015, volume_step=.01, volume_max=.095)
    p = TradeProposal("XAUUSD", "BUY", 2000, 1990, 2020, .045, "offset-grid", "test", 100)
    decision = evaluate_risk_proposal(p, **valid_args(path, broker_properties=metadata))
    assert decision.approved


def test_atomic_position_reservation_allows_only_one_competing_intent(tmp_path):
    path = tmp_path / "reservation.db"
    init_day(path)
    def reserve(index):
        return reserve_apex_position(f"intent-{index}", "XAUUSD", "BUY", f"fp-{index}",
                                     "2026-11-24", 1000, 1030, str(path),
                                     expected_role=DB_ROLE_PRODUCTION)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(reserve, range(8)))
    assert sum(results) == 1
    winner = next(i for i, result in enumerate(results) if result)
    transition_position_reservation(f"intent-{winner}", "submitted", str(path),
                                    expected_role=DB_ROLE_PRODUCTION)
    assert not release_unsubmitted_reservation(f"intent-{winner}", str(path), expected_role=DB_ROLE_PRODUCTION)
    reconciled = reconcile_on_restart(str(path), broker_trade_date="2026-11-24", broker_ts=9000,
                                      expected_role=DB_ROLE_PRODUCTION)
    assert reconciled["position_reservation"]["state"] == "submitted"


def test_expired_unsubmitted_reservation_is_released_during_restart_reconcile(tmp_path):
    path = tmp_path / "reservation-expiry.db"
    init_day(path)
    assert reserve_apex_position("expired", "XAUUSD", "BUY", "fp", "2026-11-24",
                                 1000, 1030, str(path), expected_role=DB_ROLE_PRODUCTION)
    reconciled = reconcile_on_restart(str(path), broker_trade_date="2026-11-24", broker_ts=1030,
                                      expected_role=DB_ROLE_PRODUCTION)
    assert reconciled["position_reservation"] is None
    with ApexDB(str(path)) as conn:
        assert conn.execute("SELECT 1 FROM position_reservations WHERE slot=1").fetchone() is None


def test_audit_chain_verifies_linkage_and_detects_tampering(tmp_path):
    from app.db import get_connection
    path = tmp_path / "audit-chain.db"
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    conn = get_connection(str(path))
    log_audit_event(conn, "RISK_APPROVED", "XAUUSD", None, "SUCCESS", intent_id="intent-a", expected_role=DB_ROLE_PRODUCTION)
    log_audit_event(conn, "RISK_REJECTED", "BTCUSD", None, "REJECTED", intent_id="intent-b", expected_role=DB_ROLE_PRODUCTION)
    assert verify_audit_log(conn)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE broker_audit_log SET result='ALTERED' WHERE id=1")
    conn.execute("DROP TRIGGER broker_audit_no_update")
    conn.execute("UPDATE broker_audit_log SET detail='tampered' WHERE id=1")
    assert not verify_audit_log(conn)
    conn.close()


def test_deal_component_totals_are_explicit_and_reconciled_once(tmp_path):
    path = tmp_path / "accounting.db"
    init_day(path)
    record_executed_trade("2026-11-24", "exec", "trade", str(path), expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome("2026-11-24", "net-only", "trade", -1, 1000, False, str(path), expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        row = conn.execute("SELECT gross_pnl,commission_pnl,net_pnl FROM processed_deals WHERE deal_id='net-only'").fetchone()
    assert row["gross_pnl"] is None and row["commission_pnl"] is None and row["net_pnl"] == -1
    with pytest.raises(ValueError, match="net_pnl must equal"):
        record_closed_trade_outcome("2026-11-24", "bad-components", "trade", -1, 1001, False,
            str(path), gross_pnl=0, commission_pnl=-.5, swap_pnl=0, fees_pnl=0,
            slippage_pnl=0, currency="USD", pnl_unit="account_currency", expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome("2026-11-24", "components", "trade", -1, 1002, True,
        str(path), gross_pnl=0, commission_pnl=-.5, swap_pnl=-.2, fees_pnl=-.1,
        slippage_pnl=-.2, currency="USD", pnl_unit="account_currency", expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        row = conn.execute("SELECT gross_pnl,commission_pnl,net_pnl,currency,pnl_unit FROM processed_deals WHERE deal_id='components'").fetchone()
    assert tuple(row) == (0, -.5, -1, "USD", "account_currency")
    duplicate = record_closed_trade_outcome("2026-11-24", "components", "trade", -1, 1002, True,
        str(path), gross_pnl=0, commission_pnl=-.5, swap_pnl=-.2, fees_pnl=-.1,
        slippage_pnl=-.2, currency="USD", pnl_unit="account_currency", expected_role=DB_ROLE_PRODUCTION)
    assert duplicate["duplicate"] is True
    with pytest.raises(RuntimeError, match="conflicting broker deal data"):
        record_closed_trade_outcome("2026-11-24", "components", "trade", -1, 1002, True,
            str(path), gross_pnl=0, commission_pnl=-.6, swap_pnl=-.1, fees_pnl=-.1,
            slippage_pnl=-.2, currency="USD", pnl_unit="account_currency", expected_role=DB_ROLE_PRODUCTION)


@pytest.mark.parametrize("changes", [
    {"asset": "EURUSD"}, {"direction": "LONG"}, {"intent_id": ""},
    {"playbook": " "}, {"confidence": 1.01},
])
def test_trade_proposal_rejects_invalid_identity_and_confidence(changes):
    values = dict(asset="XAUUSD", direction="BUY", entry_price=2000, sl=1990, tp=2020,
                  volume=.01, intent_id="id", playbook="test", bar_ts=100)
    values.update(changes)
    with pytest.raises(ValueError):
        TradeProposal(**values)


def test_position_realized_method_is_named_as_estimate_and_rejects_direction():
    from app.models import ApexPosition
    position = ApexPosition(ticket=1, symbol="XAUUSD", direction="NORTH", volume=.01,
                            open_price=2000, sl=1990, tp=2020, contract_size=100)
    with pytest.raises(ValueError, match="direction"):
        position.pnl_realized_estimate()
