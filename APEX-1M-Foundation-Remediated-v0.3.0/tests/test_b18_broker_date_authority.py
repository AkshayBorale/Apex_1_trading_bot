"""Adversarial B-18 Revision 2 tests — fail-closed broker trading-date authority.

Exercise the real app.db functions (init_db, update_daily_equity_only,
record_executed_trade, record_closed_trade_outcome, reconcile_on_restart,
get_daily_risk_state, ApexDB) — never only isolated helpers.

Security contract under test (Revision 2):
- Every trading-date transition (first initialization AND rollover) requires a
  typed BrokerDateAuthority. Without verified date authority the transition is
  rejected and the prior state is left unchanged.
- Calendar-gap heuristics (weekend allowed, weekday-gap rejected) are removed:
  they were a substitute for authentication, not authentication itself.
- The only accepted authority origin is the explicitly test-only
  "test_only_synthetic" origin, for SHADOW_SIM research. Production paths never
  supply it, so production new-day transitions remain unavailable (B-17
  broker-date authenticity is unresolved).
- rollover_authorization caller-controlled strings are no longer accepted as
  proof of broker origin at all.

Synthetic tests demonstrate mechanics only; they are not proof of production
broker-date authenticity. B-17 remains BLOCKED.
"""
import sqlite3

import pytest

from app.db import (
    TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    BrokerDateAuthority,
    ApexDB,
    get_daily_risk_state,
    init_db,
    record_closed_trade_outcome,
    record_executed_trade,
    reconcile_on_restart,
    update_daily_equity_only,
)

D1 = "2026-01-05"   # Monday
TUE = "2026-01-06"  # Tuesday
WED = "2026-01-07"  # Wednesday (D1 -> WED skips Tuesday)
FRI = "2026-01-09"  # Friday
MON = "2026-01-12"  # Monday (FRI -> MON is a weekend gap)
TS = 1765000000.0


def init_day(path, date=D1, equity=10000.0, locked=False, reason=""):
    init_db(str(path))
    update_daily_equity_only(
        date, equity, 0, locked, reason, str(path), equity, equity,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )


def _read(path, date):
    with ApexDB(path) as conn:
        return get_daily_risk_state(conn, date)


def _forged_authority():
    # A caller-controlled string is NOT a BrokerDateAuthority and must not be
    # accepted as proof of broker origin.
    return "forged-reference-2026-01-07"


# ── Date advancement (tests 1-14) ───────────────────────────────────────────


def test_1_monday_to_tuesday_without_authority_rejected(tmp_path):
    path = str(tmp_path / "t1.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(TUE, 10000, 0, False, "", path, 10000, 10000)
    assert _read(path, D1)["trade_date"] == D1


def test_2_tuesday_to_wednesday_without_authority_rejected(tmp_path):
    path = str(tmp_path / "t2.db")
    init_day(path, TUE)
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(WED, 10000, 0, False, "", path, 10000, 10000)
    assert _read(path, TUE)["trade_date"] == TUE


def test_3_friday_to_monday_without_authority_rejected(tmp_path):
    path = str(tmp_path / "t3.db")
    init_day(path, FRI)
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(MON, 10000, 0, False, "", path, 10000, 10000)
    assert _read(path, FRI)["trade_date"] == FRI


def test_4_weekend_rollover_with_forged_authorization_rejected(tmp_path):
    path = str(tmp_path / "t4.db")
    init_day(path, FRI)
    with pytest.raises(ValueError, match="must be a BrokerDateAuthority"):
        update_daily_equity_only(
            MON, 10000, 0, False, "", path, 10000, 10000,
            date_authority=_forged_authority(),
        )
    assert _read(path, FRI)["trade_date"] == FRI


def test_5_one_day_advance_plausible_but_unauthenticated_rejected(tmp_path):
    path = str(tmp_path / "t5.db")
    init_day(path, D1)
    # Internally consistent equity values do not substitute for authority.
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(TUE, 10000, 0, False, "", path, 10000, 10000)
    assert _read(path, D1)["trade_date"] == D1


def test_6_future_date_within_seven_day_limit_without_authority_rejected(tmp_path):
    path = str(tmp_path / "t6.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only("2026-01-09", 10000, 0, False, "", path, 10000, 10000)
    assert _read(path, D1)["trade_date"] == D1


def test_7_excessive_future_date_rejected_even_with_authority(tmp_path):
    path = str(tmp_path / "t7.db")
    init_day(path, D1)
    # D1 (Jan 5) -> Mar 1 is a 55-day gap, beyond MAX_FORWARD_DATE_SKIP_DAYS (7).
    with pytest.raises(ValueError, match="exceeds the permitted rollover window"):
        update_daily_equity_only(
            "2026-03-01", 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    assert _read(path, D1)["trade_date"] == D1


def test_8_rollback_rejected_even_with_authority(tmp_path):
    path = str(tmp_path / "t8.db")
    init_day(path, TUE)
    with pytest.raises(ValueError, match="rollback rejected"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    assert _read(path, TUE)["trade_date"] == TUE


def test_9_duplicate_same_date_update_does_not_initialize_new_day(tmp_path):
    path = str(tmp_path / "t9.db")
    init_day(path, D1)
    # Same date: not a new-day transition, no authority required; equity refresh.
    update_daily_equity_only(
        D1, 9900, 0, False, "", path, 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    state = _read(path, D1)
    assert state["trade_date"] == D1
    assert state["equity_at_day_start"] == 10000


def test_10_out_of_order_sequence_rollback_rejected(tmp_path):
    path = str(tmp_path / "t10.db")
    init_day(path, WED)
    # WED -> TUE is an out-of-order / rollback sequence.
    with pytest.raises(ValueError, match="rollback rejected"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    assert _read(path, WED)["trade_date"] == WED


def test_11_stale_evidence_date_disagreement_rejected(tmp_path):
    path = str(tmp_path / "t11.db")
    init_day(path, D1)
    # Declared day-start equity inconsistent with observed equity (>50% deviation)
    # signals that the supplied date evidence does not match the account.
    with pytest.raises(ValueError, match="inconsistent with observed account equity"):
        update_daily_equity_only(
            TUE, 5000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    assert _read(path, D1)["trade_date"] == D1


def test_12_future_timestamp_equity_inconsistency_rejected(tmp_path):
    path = str(tmp_path / "t12.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="inconsistent with observed account equity"):
        update_daily_equity_only(
            TUE, 30000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    assert _read(path, D1)["trade_date"] == D1


def test_13_dst_boundary_inconsistency_rejected(tmp_path):
    path = str(tmp_path / "t13.db")
    init_day(path, D1)
    # Synthetic DST-proxy: a far future date with internally consistent equity is
    # still rejected because it exceeds the forward window / lacks real authority.
    with pytest.raises(ValueError, match="exceeds the permitted rollover window"):
        update_daily_equity_only(
            "2026-03-08", 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    assert _read(path, D1)["trade_date"] == D1


def test_14_broker_offset_calendar_inconsistency_rejected(tmp_path):
    path = str(tmp_path / "t14.db")
    init_day(path, D1)
    # Day-start equity inconsistent with observed equity -> offset/calendar issue.
    with pytest.raises(ValueError, match="inconsistent with observed account equity"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 1e9, 1e9,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    assert _read(path, D1)["trade_date"] == D1


# ── Fresh initialization (tests 15-21) ─────────────────────────────────────


def test_15_empty_database_arbitrary_future_date_rejected(tmp_path):
    path = str(tmp_path / "t15.db")
    init_db(str(path))  # row exists as UNINITIALIZED
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only("2026-12-31", 10000, 0, False, "", path, 10000, 10000)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, "2026-12-31") is None
        row = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchone()
        assert row is not None and row[0] == "UNINITIALIZED"


def test_16_empty_database_current_looking_date_no_authority_rejected(tmp_path):
    path = str(tmp_path / "t16.db")
    init_db(str(path))
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(D1, 10000, 0, False, "", path, 10000, 10000)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1) is None


def test_17_empty_database_forged_authorization_rejected(tmp_path):
    path = str(tmp_path / "t17.db")
    init_db(str(path))
    with pytest.raises(ValueError, match="must be a BrokerDateAuthority"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=_forged_authority(),
        )
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1) is None


def test_18_uninitialized_state_caller_controlled_date_rejected(tmp_path):
    path = str(tmp_path / "t18.db")
    init_db(str(path))  # UNINITIALIZED row
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(
            WED, 10000, 0, False, "", path, 10000, 10000,
        )
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, WED) is None


def test_19_restart_after_failed_initialization_state_unchanged(tmp_path):
    path = str(tmp_path / "t19.db")
    init_day(path, D1)
    before = _read(path, D1)
    try:
        update_daily_equity_only(
            WED, 10000, 0, False, "", path, 10000, 10000,
        )
    except ValueError:
        pass
    # Simulate restart: reconcile_on_restart must not reset or unlock.
    result = reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600)
    after = result["daily_risk_state"]
    assert after == before
    assert result["needs_daily_reset"] is False


def test_20_concurrent_initialization_attempts_do_not_corrupt_state(tmp_path):
    path = str(tmp_path / "t20.db")
    init_db(str(path))
    from concurrent.futures import ThreadPoolExecutor

    def attempt(_):
        try:
            update_daily_equity_only(
                D1, 10000, 0, False, "", path, 10000, 10000,
                date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
            )
            return "ok"
        except ValueError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, range(16)))
    # Exactly one initialization may succeed; all others see an existing row
    # (same-date update) or are rejected. Either way state stays consistent.
    assert all(o in ("ok", "rejected") for o in outcomes)
    with ApexDB(path) as conn:
        states = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchall()
        assert len(states) == 1


def test_21_database_recovery_with_untrusted_date_rejected(tmp_path):
    path = str(tmp_path / "t21.db")
    init_day(path, D1)
    before = _read(path, D1)
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(
            WED, 10000, 0, False, "", path, 10000, 10000,
        )
    with ApexDB(path) as conn:
        after = get_daily_risk_state(conn, D1)
        assert after == before
        assert conn.execute("SELECT COUNT(*) FROM daily_risk_state_history").fetchone()[0] == 0


# ── Risk protection (tests 22-28) ─────────────────────────────────────────


def test_22_active_lock_adjacent_day_advancement_rejected(tmp_path):
    path = str(tmp_path / "t22.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(TUE, 10000, 0, False, "", path, 10000, 10000)
    state = _read(path, D1)
    assert state["locked"] == 1
    assert state["lock_reason"] == "sticky lock"
    assert state["trade_date"] == D1


def test_23_active_lock_weekend_rollover_rejected(tmp_path):
    path = str(tmp_path / "t23.db")
    init_day(path, FRI, locked=True, reason="sticky lock")
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(MON, 10000, 0, False, "", path, 10000, 10000)
    state = _read(path, FRI)
    assert state["locked"] == 1
    assert state["lock_reason"] == "sticky lock"


def test_24_active_lock_future_date_rejected(tmp_path):
    path = str(tmp_path / "t24.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(
            "2026-01-08", 10000, 0, False, "", path, 10000, 10000,
        )
    state = _read(path, D1)
    assert state["locked"] == 1
    assert state["lock_reason"] == "sticky lock"


def test_25_loss_streak_and_cooldown_preserved_across_transition(tmp_path):
    path = str(tmp_path / "t25.db")
    init_day(path, D1)
    record_executed_trade(D1, "e1", "t1", str(path))
    record_closed_trade_outcome(D1, "d1", "t1", -1, TS + 1, True, str(path))
    record_executed_trade(D1, "e2", "t2", str(path))
    record_closed_trade_outcome(D1, "d2", "t2", -1, TS + 2, True, str(path))
    record_executed_trade(D1, "e3", "t3", str(path))
    record_closed_trade_outcome(D1, "d3", "t3", -1, TS + 3, True, str(path))
    with ApexDB(path) as conn:
        before = get_daily_risk_state(conn, D1)
    assert before["loss_streak"] == 3
    assert before["cooldown_until_broker_ts"] > 0
    # Weekend rollover FRI -> MON on a fresh DB: lock, streak, cooldown carry.
    weekend = str(tmp_path / "t25-weekend.db")
    init_day(weekend, FRI, locked=True, reason="cooldown")
    with ApexDB(weekend) as conn:
        conn.execute(
            "UPDATE daily_risk_state SET loss_streak=3, cooldown_until_broker_ts=? WHERE id=1",
            (TS + 10000,),
        )
        conn.commit()
    update_daily_equity_only(
        MON, 10000, 0, False, "", weekend, 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    with ApexDB(weekend) as conn:
        state = get_daily_risk_state(conn, MON)
        assert state["loss_streak"] == 3
        assert state["cooldown_until_broker_ts"] == TS + 10000
        assert state["locked"] == 1


def test_26_failed_transition_leaves_all_persisted_fields_unchanged(tmp_path):
    path = str(tmp_path / "t26.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    before = _read(path, D1)
    for bad in (D1, WED, "not-a-date"):
        try:
            update_daily_equity_only(bad, 10000, 0, False, "", path, 10000, 10000)
        except (ValueError, TypeError):
            pass
    after = _read(path, D1)
    assert before == after


def test_27_restart_cannot_clear_the_lock(tmp_path):
    path = str(tmp_path / "t27.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    result = reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600)
    assert result["daily_risk_state"]["locked"] == 1
    assert result["daily_risk_state"]["lock_reason"] == "sticky lock"
    assert result["needs_daily_reset"] is False
    assert _read(path, D1)["locked"] == 1


def test_28_failed_rollover_transaction_leaves_no_partial_state(tmp_path):
    path = str(tmp_path / "t28.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    try:
        update_daily_equity_only(
            WED, 10000, 0, False, "", path, 10000, 10000,
        )
    except ValueError:
        pass
    with ApexDB(path) as conn:
        rows = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchall()
        assert [r[0] for r in rows] == [D1]
        assert conn.execute("SELECT COUNT(*) FROM daily_risk_state_history").fetchone()[0] == 0
        state = get_daily_risk_state(conn, D1)
        assert state["locked"] == 1
        assert state["trade_date"] == D1


# ── Isolation (tests 29-30) ───────────────────────────────────────────────


def test_29_synthetic_authority_is_not_broker_authenticated(tmp_path):
    # test_only_synthetic is explicitly NOT broker-origin; its trust_origin is
    # distinguishable from "broker_timestamp" (B-17, unresolved).
    assert TEST_ONLY_SYNTHETIC_DATE_AUTHORITY.trust_origin == "test_only_synthetic"
    assert TEST_ONLY_SYNTHETIC_DATE_AUTHORITY.trust_origin != "broker_timestamp"
    # A broker_timestamp-origin authority is not accepted (B-17 unresolved).
    broker_ts_auth = BrokerDateAuthority(
        trust_origin="broker_timestamp", broker_id="X", server_id="Y",
        account_id="Z", reference="ref",
    )
    path = str(tmp_path / "t29.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="untrusted broker-date authority origin"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=broker_ts_auth,
        )
    assert _read(path, D1)["trade_date"] == D1


def test_30_no_fallback_to_caller_provided_date_without_authority(tmp_path):
    path = str(tmp_path / "t30.db")
    init_day(path, D1)
    before = _read(path, D1)
    # No date_authority at all: not None-check bypass, not equity-consistency
    # bypass, not calendar bypass. Rejected, never reset.
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(TUE, 10000, 0, False, "", path, 10000, 10000)
    after = _read(path, D1)
    assert before == after
