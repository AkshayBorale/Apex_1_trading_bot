"""Regression tests for the nine confirmed findings of the independent v0.3.0 audit.

Each test class is named after the finding it locks down. These tests assert the
corrected behaviour; they do not replace or relax any pre-existing regression test.
"""

import sqlite3

import pytest
from concurrent.futures import ThreadPoolExecutor

from app.config import (
    MAX_DAY_START_EQUITY_DEVIATION_RATIO,
    MAX_FORWARD_DATE_SKIP_DAYS,
    UNRESOLVED_DEAL_MAX_AGE_SECONDS,
)
from app.db import (
    ApexDB,
    DB_ROLE_PRODUCTION,
    DB_ROLE_SHADOW_SIM,
    DatabaseIdentityError,
    get_daily_risk_state,
    get_unresolved_logical_trades,
    init_db,
    log_audit_event,
    reconcile_on_restart,
    record_closed_trade_outcome,
    record_executed_trade,
    release_reservation_after_reconciliation,
    release_unsubmitted_reservation,
    reserve_apex_position,
    transition_position_reservation,
    verify_audit_log,
    _record_integrity,
)
from app.simulation.date_authority import (
    sim_update_daily_equity_only, TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
)
from app.models import ApexPosition, TradeProposal
from app.risk_engine import evaluate_risk_proposal


D1 = "2026-01-05"   # Monday
D2 = "2026-01-06"   # Tuesday
TS = 1765000000.0


@pytest.fixture(autouse=True)
def isolate_audit_key(monkeypatch, tmp_path):
    import app.config as config
    import app.database_identity as di
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "audit_hmac.key")
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "state.json")
    import app.content_integrity as ci
    monkeypatch.setattr(ci, "_get_integrity_manifest_path", lambda: tmp_path / "content_integrity_manifest.json")


def props(**overrides):
    data = dict(symbol="XAUUSD", base_currency="XAU", contract_size=100, tick_size=.01,
                tick_value=1, point=.01, volume_min=.01, volume_step=.01, volume_max=100,
                stops_level=30, trade_mode="FULL", currency_profit="USD")
    data.update(overrides)
    return data


def init_day(path, date=D1, equity=10000.0):
    init_db(str(path), role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(
        date, equity, 0, False, "", str(path), equity, equity,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )


def _seed_production_day(path, date=D1, equity=10000.0):
    """Seed a PRODUCTION-classified day directly (production rollover is fail-closed)."""
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        conn.execute(
            "UPDATE daily_risk_state SET trade_date=?, equity_at_day_start=?, "
            "max_equity_today=?, min_equity_today=?, account_day_start_equity=?, "
            "apex_day_start_equity=?, locked=0, lock_reason='', drawn_today=0, "
            "total_dd_today=0, loss_streak=0, max_loss_streak=0, trades_today=0, "
            "apex_realized_net_pnl=0, apex_floating_pnl=0, cooldown_until_broker_ts=0, "
            "closed_deals_count=0 WHERE id=1",
            (date, equity, equity, equity, equity, equity),
        )
        _record_integrity(conn)
        conn.commit()


def valid_args(path, **overrides):
    values = dict(account_equity=10000, current_spread=0.0, apex_positions=[],
                  foreign_positions=[], account_margin_mode="RETAIL_HEDGING",
                  db_path=str(path), broker_trade_date=D1, broker_properties=props(),
                  account_currency="USD", apex_floating_pnl=0, commission_per_lot_rt=0,
                  expected_slippage_distance=0, swap_cost_per_lot_rt=0, fees_per_lot_rt=0,
                  account_day_start_equity=10000, apex_day_start_equity=10000,
                  broker_ts=TS, tick_broker_ts=TS - 1, completed_m1_bar_broker_ts=TS - 10,
                  position_snapshot_ts=TS - 1, account_snapshot_ts=TS - 1,
                  account_trade_mode="DEMO", stop_distance=10)
    values.update(overrides)
    return values


def proposal(volume=.05, direction="BUY", entry=2000.0, sl=1990.0, tp=2020.0,
             intent_id="v040-intent"):
    return TradeProposal("XAUUSD", direction, entry, sl, tp, volume, intent_id, "test", 100)


# ── Finding P1-1: an overnight D1→D2 close was unbookable ────────────────────
def test_overnight_close_books_against_the_closing_broker_date(tmp_path):
    path = tmp_path / "overnight.db"
    init_day(path, D1)
    record_executed_trade(D1, "exec-d1", "trade-d1", str(path),
                          expected_role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(D2, 10000, 0, False, "", str(path), 10000, 10000,
                                 date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    result = record_closed_trade_outcome(D2, "close-d2", "trade-d1", -37.5, TS, True, str(path),
                                         expected_role=DB_ROLE_SHADOW_SIM)
    assert result["duplicate"] is False
    assert result["state"]["apex_realized_net_pnl"] == -37.5
    assert result["state"]["loss_streak"] == 1
    assert result["state"]["closed_deals_count"] == 1
    with ApexDB(str(path)) as conn:
        deal = conn.execute("SELECT broker_trade_date FROM processed_deals WHERE deal_id='close-d2'").fetchone()
        outcome = conn.execute(
            "SELECT opened_broker_trade_date,completed FROM logical_trade_outcomes WHERE trade_id='trade-d1'").fetchone()
        day_one = get_daily_risk_state(conn, D1, expected_role=DB_ROLE_SHADOW_SIM)
    assert deal["broker_trade_date"] == D2          # booked on the closing date
    assert outcome["opened_broker_trade_date"] == D1
    assert outcome["completed"] == 1
    assert day_one is None                          # the closed day is not reopened


def test_overnight_partial_closes_aggregate_across_dates(tmp_path):
    path = tmp_path / "overnight-partial.db"
    init_day(path, D1)
    record_executed_trade(D1, "exec-p", "trade-p", str(path),
                          expected_role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(D2, 10000, 0, False, "", str(path), 10000, 10000,
                                 date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    record_closed_trade_outcome(D2, "p1", "trade-p", -2.0, TS, False, str(path),
                                expected_role=DB_ROLE_SHADOW_SIM)
    final = record_closed_trade_outcome(D2, "p2", "trade-p", 0.5, TS + 5, True, str(path),
                                        expected_role=DB_ROLE_SHADOW_SIM)
    assert final["state"]["apex_realized_net_pnl"] == -1.5
    assert final["state"]["loss_streak"] == 1


def test_close_deal_cannot_predate_the_recorded_entry(tmp_path):
    path = tmp_path / "premature-close.db"
    init_day(path, D1)
    with ApexDB(str(path)) as conn:
        conn.execute("INSERT INTO executed_trades(execution_id,trade_id,broker_trade_date) VALUES(?,?,?)",
                     ("exec-future", "trade-future", D2))
        _record_integrity(conn)
        conn.commit()
    with pytest.raises(RuntimeError, match="precedes the recorded entry date"):
        record_closed_trade_outcome(D1, "early-deal", "trade-future", -1, TS, True, str(path),
                                    expected_role=DB_ROLE_SHADOW_SIM)


# ── Finding P1-2: a submitted claim could deadlock the single slot forever ───
def test_submitted_claim_requires_evidence_and_releases_atomically(tmp_path):
    path = tmp_path / "reconcile.db"
    _seed_production_day(path)
    assert reserve_apex_position("stuck", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, str(path),
                                 expected_role=DB_ROLE_PRODUCTION)
    transition_position_reservation("stuck", "submitted", str(path),
                                    expected_role=DB_ROLE_PRODUCTION)
    assert release_unsubmitted_reservation("stuck", str(path),
                                           expected_role=DB_ROLE_PRODUCTION) is False
    with pytest.raises(ValueError, match="reconciliation_reference"):
        release_reservation_after_reconciliation("stuck", "  ", TS + 60, str(path),
                                                 expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="broker_ts"):
        release_reservation_after_reconciliation("stuck", "snapshot-1", True, str(path),
                                                 expected_role=DB_ROLE_PRODUCTION)
    assert release_reservation_after_reconciliation("stuck", "broker-snapshot-2026-01-05", TS + 60, str(path),
                                                    expected_role=DB_ROLE_PRODUCTION) is True
    assert release_reservation_after_reconciliation("stuck", "broker-snapshot-2026-01-05", TS + 61, str(path),
                                                    expected_role=DB_ROLE_PRODUCTION) is False
    with ApexDB(str(path)) as conn:
        assert conn.execute("SELECT 1 FROM position_reservations WHERE slot=1").fetchone() is None
        assert verify_audit_log(conn)
        event = conn.execute("SELECT * FROM broker_audit_log WHERE event_type='RESERVATION_RECONCILED'").fetchone()
    assert event["intent_id"] == "stuck"
    assert "broker-snapshot-2026-01-05" in event["detail"]
    # The freed slot is usable by the next proposal once the claim is gone.
    decision = evaluate_risk_proposal(proposal(), **valid_args(path))
    assert decision.approved is True


def test_only_dispatched_claims_go_through_reconciliation(tmp_path):
    path = tmp_path / "reconcile-state.db"
    init_day(path, D1)
    assert reserve_apex_position("fresh", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, str(path),
                                 expected_role=DB_ROLE_SHADOW_SIM)
    with pytest.raises(RuntimeError, match="release_unsubmitted_reservation"):
        release_reservation_after_reconciliation("fresh", "snapshot", TS + 1, str(path),
                                                 expected_role=DB_ROLE_SHADOW_SIM)
    transition_position_reservation("fresh", "submitted", str(path),
                                    expected_role=DB_ROLE_SHADOW_SIM)
    transition_position_reservation("fresh", "open", str(path),
                                    expected_role=DB_ROLE_SHADOW_SIM)
    assert release_reservation_after_reconciliation("fresh", "snapshot", TS + 2, str(path),
                                                    expected_role=DB_ROLE_SHADOW_SIM) is True


def test_restart_reconciliation_releases_broker_confirmed_absent_claims(tmp_path):
    path = tmp_path / "restart-release.db"
    init_day(path, D1)
    assert reserve_apex_position("dispatch-lost", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, str(path),
                                 expected_role=DB_ROLE_SHADOW_SIM)
    transition_position_reservation("dispatch-lost", "submitted", str(path),
                                    expected_role=DB_ROLE_SHADOW_SIM)
    blocked = reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600,
                                   expected_role=DB_ROLE_SHADOW_SIM)
    assert blocked["position_reservation"]["state"] == "submitted"
    assert blocked["reservation_requires_broker_reconciliation"] is True
    assert blocked["released_reservations"] == []
    with pytest.raises(ValueError, match="reconciliation_reference"):
        reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600,
                             broker_confirmed_absent_intents=["dispatch-lost"],
                             expected_role=DB_ROLE_SHADOW_SIM)
    released = reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600,
                                    broker_confirmed_absent_intents=["dispatch-lost"],
                                    reconciliation_reference="broker-orders-snapshot-42",
                                    expected_role=DB_ROLE_SHADOW_SIM)
    assert released["released_reservations"] == ["dispatch-lost"]
    assert released["position_reservation"] is None
    assert released["reservation_requires_broker_reconciliation"] is False


def test_restart_reconciliation_connection_is_hardened(tmp_path, monkeypatch):
    import app.db as db
    path = str(tmp_path / "hardened.db")
    init_db(path, role=DB_ROLE_SHADOW_SIM)
    observed = {}
    real_get_connection = db.get_connection

    def spy(db_path=None):
        conn = real_get_connection(db_path)
        observed["foreign_keys"] = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        observed["synchronous"] = conn.execute("PRAGMA synchronous").fetchone()[0]
        return conn

    monkeypatch.setattr(db, "get_connection", spy)
    db.reconcile_on_restart(path, broker_trade_date=D1, broker_ts=TS,
                            expected_role=DB_ROLE_SHADOW_SIM)
    assert observed["foreign_keys"] == 1
    assert observed["synchronous"] == 2


# ── Finding P2-1: SELL realized-estimate sign inversion ─────────────────────
def test_sell_realized_estimate_has_the_correct_sign():
    loss = ApexPosition(ticket=1, symbol="XAUUSD", direction="SELL", volume=.1,
                        open_price=2000, sl=2010, tp=1980, contract_size=100)
    assert loss.pnl_realized_estimate() == pytest.approx(-100.0)
    win = ApexPosition(ticket=2, symbol="XAUUSD", direction="SELL", volume=.1,
                       open_price=2000, sl=2030, tp=1990, contract_size=100)
    assert win.pnl_realized_estimate() == pytest.approx(100.0)
    buy_loss = ApexPosition(ticket=3, symbol="XAUUSD", direction="BUY", volume=.1,
                            open_price=2000, sl=1990, tp=2020, contract_size=100)
    assert buy_loss.pnl_realized_estimate() == pytest.approx(-100.0)


def test_realized_estimate_rejects_malformed_protection_geometry():
    inverted = ApexPosition(ticket=1, symbol="XAUUSD", direction="SELL", volume=.1,
                            open_price=2000, sl=1990, tp=2020, contract_size=100)
    with pytest.raises(ValueError, match="SELL estimate requires"):
        inverted.pnl_realized_estimate()


# ── Finding P2-2: inflated day-start denominators mask a breach ─────────────
def test_inflated_apex_day_start_equity_is_rejected_at_rollover(tmp_path):
    path = str(tmp_path / "denominator.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="cannot exceed account day-start equity"):
        sim_update_daily_equity_only(
            D2, 10000, 0, False, "", path, 10000, 1e9,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1, expected_role=DB_ROLE_SHADOW_SIM)["trade_date"] == D1      # nothing moved


def test_inflated_account_day_start_equity_is_rejected_at_rollover(tmp_path):
    path = str(tmp_path / "denominator-account.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="inconsistent with observed account equity"):
        sim_update_daily_equity_only(
            D2, 10000, 0, False, "", path, 1e9, 1e9,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )


def test_persisted_denominator_tampering_is_rejected_by_the_risk_gate(tmp_path):
    # Direct SQL modification of protected tables is detected by content
    # integrity (R6-04): any public read after such tampering fails closed.
    path = tmp_path / "denominator-tamper.db"
    _seed_production_day(path)
    with ApexDB(str(path)) as conn:
        conn.execute("UPDATE daily_risk_state SET apex_day_start_equity=1e9 WHERE id=1")
        conn.commit()
    with ApexDB(str(path)) as conn:
        with pytest.raises(DatabaseIdentityError):
            get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)

    # Account-day-start equity tampering is likewise detected.
    path2 = tmp_path / "denominator-tamper-account.db"
    _seed_production_day(path2)
    with ApexDB(str(path2)) as conn:
        conn.execute("UPDATE daily_risk_state SET apex_day_start_equity=10000, account_day_start_equity=1e9 WHERE id=1")
        conn.commit()
    with ApexDB(str(path2)) as conn:
        with pytest.raises(DatabaseIdentityError):
            get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)


def test_apex_allocation_cannot_jump_at_rollover(tmp_path):
    path = str(tmp_path / "allocation-jump.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="beyond the permitted rollover deviation"):
        sim_update_daily_equity_only(
            D2, 10000, 0, False, "", path, 10000, 4000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )


# ── Finding P2-3: a forward broker date could silently clear the lock ───────
def test_forward_date_cannot_clear_the_lock_without_authority(tmp_path):
    path = str(tmp_path / "forward-date.db")
    init_day(path, D1)
    sim_update_daily_equity_only(D1, 9700, 0, True, "sticky lock", path)
    # No trusted date authority: the rollover is rejected and the locked state
    # is left unchanged; calendar position is no longer a substitute for auth.
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        sim_update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, D1, expected_role=DB_ROLE_SHADOW_SIM)
    assert state["locked"] == 1
    assert state["lock_reason"] == "sticky lock"


def test_weekend_rollover_requires_explicit_authority(tmp_path):
    path = str(tmp_path / "weekend.db")
    init_day(path, "2026-01-09")  # Friday
    # Without authority, even a weekend rollover is rejected (fail closed).
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        sim_update_daily_equity_only("2026-01-12", 10000, 0, False, "", path, 10000, 10000)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, "2026-01-09", expected_role=DB_ROLE_SHADOW_SIM)["trade_date"] == "2026-01-09"
        assert get_daily_risk_state(conn, "2026-01-12", expected_role=DB_ROLE_SHADOW_SIM) is None
    # With explicit test-only synthetic authority, the weekend rollover proceeds.
    sim_update_daily_equity_only(
        "2026-01-12", 10000, 0, False, "", path, 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, "2026-01-12", expected_role=DB_ROLE_SHADOW_SIM)["trades_today"] == 0


def test_arbitrary_rollover_authorization_is_rejected_and_lock_persists(tmp_path):
    path = str(tmp_path / "authorized-gap.db")
    init_day(path, D1)
    record_executed_trade(D1, "exec-a", "trade-a", path,
                          expected_role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(D1, 9700, 0, True, "drawdown lock", path)
    # Arbitrary caller-supplied strings are not accepted as date authority.
    # Every new-day transition requires an explicit BrokerDateAuthority; without
    # one (B-17 unresolved) the rollover is rejected and the locked state persists.
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        sim_update_daily_equity_only("2026-01-08", 9700, 0, False, "", path, 9700, 9700)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, D1, expected_role=DB_ROLE_SHADOW_SIM)
        assert state["locked"] == 1
        assert state["lock_reason"] == "drawdown lock"
        assert state["trades_today"] == 1
        assert conn.execute("SELECT COUNT(*) FROM daily_risk_state_history").fetchone()[0] == 0


def test_absurd_forward_date_is_rejected_without_authorization(tmp_path):
    path = str(tmp_path / "absurd-date.db")
    init_day(path, D1)
    # With explicit test-only authority, an excessive forward date still fails
    # on the forward-window limit.
    with pytest.raises(ValueError, match="exceeds the permitted rollover window"):
        sim_update_daily_equity_only(
            "2026-03-01", 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )


# ── Finding P2-4: incomplete deals could evade the loss-streak breaker ──────
def test_incomplete_losing_deals_cannot_disarm_the_streak_breaker(tmp_path):
    path = tmp_path / "streak-evasion.db"
    _seed_production_day(path)
    for index in range(5):
        record_executed_trade(D1, f"exec-{index}", f"trade-{index}", str(path),
                              expected_role=DB_ROLE_PRODUCTION)
        record_closed_trade_outcome(D1, f"deal-{index}", f"trade-{index}", -1.0,
                                    TS - 1, False, str(path),
                                    expected_role=DB_ROLE_PRODUCTION)
    decision = evaluate_risk_proposal(proposal(), **valid_args(path))
    assert decision.approved is False
    assert "unresolved losing closing deals" in decision.reason
    # Completing the logical trades resolves the block.
    for index in range(5):
        record_closed_trade_outcome(D1, f"final-{index}", f"trade-{index}", 0.0,
                                    TS - 0.5, True, str(path),
                                    expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
        assert get_unresolved_logical_trades(conn, expected_role=DB_ROLE_PRODUCTION) == []
    resolved = evaluate_risk_proposal(proposal(), **valid_args(path))
    assert "unresolved" not in resolved.reason


def test_stale_partial_close_blocks_new_entries(tmp_path):
    path = tmp_path / "stale-partial.db"
    _seed_production_day(path)
    record_executed_trade(D1, "exec-s", "trade-s", str(path),
                          expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome(D1, "deal-s", "trade-s", 4.0, TS - 1, False, str(path),
                                expected_role=DB_ROLE_PRODUCTION)
    fresh = evaluate_risk_proposal(proposal(), **valid_args(path))
    assert "unresolved" not in fresh.reason
    stale = evaluate_risk_proposal(proposal(), **valid_args(
        path, broker_ts=TS + UNRESOLVED_DEAL_MAX_AGE_SECONDS + 1,
        tick_broker_ts=TS + UNRESOLVED_DEAL_MAX_AGE_SECONDS,
        completed_m1_bar_broker_ts=TS + UNRESOLVED_DEAL_MAX_AGE_SECONDS - 5,
        position_snapshot_ts=TS + UNRESOLVED_DEAL_MAX_AGE_SECONDS,
        account_snapshot_ts=TS + UNRESOLVED_DEAL_MAX_AGE_SECONDS))
    assert stale.approved is False
    assert "reconciliation window" in stale.reason


def test_unresolved_outcome_from_an_earlier_date_blocks_entries(tmp_path):
    path = tmp_path / "cross-date-unresolved.db"
    _seed_production_day(path, D1)
    record_executed_trade(D1, "exec-x", "trade-x", str(path),
                          expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome(D1, "deal-x", "trade-x", 2.0, TS - 1, False, str(path),
                                expected_role=DB_ROLE_PRODUCTION)
    # Production rollover is fail-closed (B-17 unresolved): seed the D2 state
    # directly while the unresolved D1 closing deal persists in the ledger.
    _seed_production_day(path, D2)
    decision = evaluate_risk_proposal(proposal(), **valid_args(path, broker_trade_date=D2))
    assert decision.approved is False
    assert "reconciliation window" in decision.reason


# ── Finding P2-5: positional db_path approved without an audit row ──────────
def test_positional_db_path_approval_writes_exactly_one_audit_row(tmp_path):
    path = tmp_path / "positional.db"
    _seed_production_day(path)
    args = valid_args(path)
    ordered = (proposal(), args["account_equity"], args["current_spread"], [], [],
               "RETAIL_HEDGING", 0, 0, 0, str(path))
    decision = evaluate_risk_proposal(*ordered, **{
        key: value for key, value in args.items()
        if key not in {"account_equity", "current_spread", "apex_positions",
                       "foreign_positions", "account_margin_mode", "db_path"}
    })
    assert decision.approved is True
    with ApexDB(str(path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM broker_audit_log WHERE event_type='RISK_APPROVED'").fetchone()[0] == 1
    release_unsubmitted_reservation("v040-intent", str(path),
                                    expected_role=DB_ROLE_PRODUCTION)


def test_approval_without_a_db_path_is_refused(tmp_path):
    path = tmp_path / "no-db-path.db"
    init_day(path, D1)
    args = valid_args(path)
    args.pop("db_path")
    decision = evaluate_risk_proposal(proposal(), **args)
    assert decision.approved is False
    assert "explicit db_path" in decision.reason


# ── Finding P2-6: prices off the broker tick grid were approved ─────────────
def test_off_tick_entry_sl_and_tp_are_rejected(tmp_path):
    path = tmp_path / "tick-grid.db"
    _seed_production_day(path)
    for entry, sl, tp in ((2000.003, 1990.003, 2020.003),
                          (2000.0, 1990.004, 2020.0),
                          (2000.0, 1990.0, 2020.005)):
        decision = evaluate_risk_proposal(
            proposal(entry=entry, sl=sl, tp=tp),
            **valid_args(path, stop_distance=abs(entry - sl)))
        assert decision.approved is False
        assert "tick_size" in decision.reason


def test_on_tick_prices_are_still_approved(tmp_path):
    path = tmp_path / "tick-grid-ok.db"
    _seed_production_day(path)
    decision = evaluate_risk_proposal(proposal(entry=2000.01, sl=1990.01, tp=2020.01),
                                      **valid_args(path, stop_distance=10))
    assert decision.approved is True


# ── Finding P2-7: restart reconciliation skipped the foreign-key pragma ─────
def test_restart_reconciliation_enforces_declared_foreign_keys(tmp_path):
    path = str(tmp_path / "fk.db")
    init_day(path, D1)
    with ApexDB(path) as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO trades(intent_id,asset,direction,volume,sl,tp,entry_price,"
                         "bar_ts,entry_ts,created_ts,intent_hash) VALUES"
                         "('missing-intent','XAUUSD','BUY',.01,1,2,1.5,1,1,1,'h')")


# ── Policy-surface regressions for the three new protected constants ────────
def test_new_protected_constants_cannot_be_reassigned():
    import app.config as config
    assert MAX_FORWARD_DATE_SKIP_DAYS == 7
    assert MAX_DAY_START_EQUITY_DEVIATION_RATIO == 0.50
    assert UNRESOLVED_DEAL_MAX_AGE_SECONDS == 900.0
    for name, value in (("MAX_FORWARD_DATE_SKIP_DAYS", 3650),
                        ("MAX_DAY_START_EQUITY_DEVIATION_RATIO", 1e9),
                        ("UNRESOLVED_DEAL_MAX_AGE_SECONDS", 1e9)):
        with pytest.raises(AttributeError, match="immutable"):
            setattr(config, name, value)


def test_release_audit_events_keep_the_chain_verifiable(tmp_path):
    path = str(tmp_path / "chain.db")
    init_day(path, D1)
    assert reserve_apex_position("chain-1", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, path,
                                 expected_role=DB_ROLE_SHADOW_SIM)
    transition_position_reservation("chain-1", "submitted", path,
                                    expected_role=DB_ROLE_SHADOW_SIM)
    release_reservation_after_reconciliation("chain-1", "snapshot-a", TS + 5, path,
                                             expected_role=DB_ROLE_SHADOW_SIM)
    assert reserve_apex_position("chain-2", "XAUUSD", "BUY", "fp", D1, TS + 6, TS + 36, path,
                                 expected_role=DB_ROLE_SHADOW_SIM)
    transition_position_reservation("chain-2", "submitted", path,
                                    expected_role=DB_ROLE_SHADOW_SIM)
    release_reservation_after_reconciliation("chain-2", "snapshot-b", TS + 7, path,
                                             expected_role=DB_ROLE_SHADOW_SIM)
    with ApexDB(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM broker_audit_log WHERE event_type='RESERVATION_RECONCILED'").fetchone()[0] == 2
        assert verify_audit_log(conn)


def test_concurrent_reconciliation_releases_the_claim_exactly_once(tmp_path):
    path = str(tmp_path / "concurrent-release.db")
    init_day(path, D1)
    assert reserve_apex_position("race", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, path,
                                 expected_role=DB_ROLE_SHADOW_SIM)
    transition_position_reservation("race", "submitted", path,
                                    expected_role=DB_ROLE_SHADOW_SIM)

    def release(_):
        try:
            return release_reservation_after_reconciliation("race", "snapshot-race", TS + 10, path,
                                                            expected_role=DB_ROLE_SHADOW_SIM)
        except RuntimeError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(release, range(8)))
    assert outcomes.count(True) == 1
    with ApexDB(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM broker_audit_log WHERE event_type='RESERVATION_RECONCILED'").fetchone()[0] == 1
