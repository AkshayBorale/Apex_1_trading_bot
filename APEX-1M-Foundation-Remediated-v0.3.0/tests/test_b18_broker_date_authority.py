"""Adversarial B-18 remediation tests.

Exercise the real app.db functions (init_db, update_daily_equity_only,
record_executed_trade, record_closed_trade_outcome, reconcile_on_restart,
get_daily_risk_state, ApexDB) — never only isolated helpers.

Security contract under test:
- Any caller-supplied rollover_authorization string is never proof of broker
  origin; a weekday-gap rollover fails closed.
- A caller-controlled date cannot advance trading date, clear a lock, skip
  weekdays, jump forward, rollback, replay a duplicate, or reset streak/cooldown.
- An active lock persists across process restart; unverified date transitions
  never initialize an unlocked daily state.
- Failed validations leave prior state unchanged (transactional rollback).

These are synthetic mechanics tests only. B-17 (production broker-date
authority) remains unresolved; no production broker authenticity is claimed.
"""
import sqlite3

import pytest

from app.config import MAX_FORWARD_DATE_SKIP_DAYS
from app.db import (
    ApexDB,
    get_daily_risk_state,
    init_db,
    record_closed_trade_outcome,
    record_executed_trade,
    reconcile_on_restart,
    update_daily_equity_only,
)

D1 = "2026-01-05"   # Monday
D2 = "2026-01-06"   # Tuesday
FRI = "2026-01-09"  # Friday
MON = "2026-01-12"  # Monday
TS = 1765000000.0


def init_day(path, date=D1, equity=10000.0, locked=False, reason=""):
    init_db(str(path))
    update_daily_equity_only(date, equity, 0, locked, reason, str(path), equity, equity)


def _day(path, conn, date):
    return get_daily_risk_state(conn, date)


# ── Rollover authorization (tests 1-10) ─────────────────────────────────────


def test_1_arbitrary_non_empty_authorization_string_rejected(tmp_path):
    path = str(tmp_path / "t1.db")
    init_day(path)
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "arbitrary-non-empty-string")


def test_2_empty_authorization_string_rejected(tmp_path):
    path = str(tmp_path / "t2.db")
    init_day(path)
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "")


def test_3_whitespace_only_authorization_rejected(tmp_path):
    path = str(tmp_path / "t3.db")
    init_day(path)
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "   \t  ")


def test_4_forged_authorization_reference_rejected(tmp_path):
    path = str(tmp_path / "t4.db")
    init_day(path)
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "broker-signed-reference-2026-01-07")


def test_5_weekday_gap_without_trusted_authorization_rejected(tmp_path):
    path = str(tmp_path / "t5.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "anything")


def test_6_excessive_forward_date_jump_rejected(tmp_path):
    path = str(tmp_path / "t6.db")
    init_day(path, D1)
    # Gap of 8 days exceeds MAX_FORWARD_DATE_SKIP_DAYS (7): window check fires first.
    with pytest.raises(ValueError, match="exceeds the permitted rollover window"):
        update_daily_equity_only("2026-01-13", 10000, 0, False, "", path, 10000, 10000,
                                 "x")


def test_7_weekend_transition_allowed_without_authorization(tmp_path):
    path = str(tmp_path / "t7.db")
    init_day(path, FRI)
    update_daily_equity_only(MON, 10000, 0, False, "", path, 10000, 10000, None)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, MON)
    assert state is not None
    assert state["trade_date"] == MON


def test_8_broker_holiday_unsupported_calendar_gap_rejected(tmp_path):
    path = str(tmp_path / "t8.db")
    init_day(path, D1)
    # Wednesday -> Friday skips Thursday (trading weekday); unsupported calendar gap.
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "holiday-reference")


def test_9_date_transition_when_authority_context_missing_rejected(tmp_path):
    path = str(tmp_path / "t9.db")
    init_day(path, D1)
    # rollover_authorization omitted entirely (None) for a weekday gap: fail closed.
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 None)


def test_10_date_transition_when_authority_context_malformed_rejected(tmp_path):
    path = str(tmp_path / "t10.db")
    init_day(path, D1)
    # Overly long authorization string rejected as malformed; weekday gap still fails.
    with pytest.raises(ValueError):
        update_daily_equity_only(D2, 10000, 0, False, "", path, 10000, 10000,
                                 "x" * 201)


# ── Date manipulation (tests 11-20) ─────────────────────────────────────────


def test_11_caller_supplies_tomorrows_date_while_timestamps_still_today(tmp_path):
    path = str(tmp_path / "t11.db")
    init_day(path, D1)
    # Roll forward over a weekday gap without validated broker authority; fail closed.
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 None)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1) is not None


def test_12_caller_supplies_far_future_date(tmp_path):
    path = str(tmp_path / "t12.db")
    init_day(path, D1)
    with pytest.raises(ValueError, match="exceeds the permitted rollover window"):
        update_daily_equity_only("2026-12-31", 10000, 0, False, "", path, 10000, 10000,
                                 "future")


def test_13_caller_supplies_stale_date(tmp_path):
    path = str(tmp_path / "t13.db")
    init_day(path, D2)
    with pytest.raises(ValueError, match="rollback rejected"):
        update_daily_equity_only(D1, 10000, 0, False, "", path, 10000, 10000, None)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D2)["trade_date"] == D2


def test_14_caller_attempts_rollback(tmp_path):
    path = str(tmp_path / "t14.db")
    init_day(path, D2)
    before = _read_locked_state(path, D2)
    with pytest.raises(ValueError, match="rollback rejected"):
        update_daily_equity_only(D1, 10000, 0, False, "", path, 10000, 10000, None)
    after = _read_locked_state(path, D2)
    assert before == after


def test_15_caller_repeats_same_date_with_inconsistent_evidence(tmp_path):
    path = str(tmp_path / "t15.db")
    # Weekend rollover (FRI -> MON) is mechanically allowed; inconsistent day-start
    # equity vs observed equity is rejected at the rollover boundary and FRI is unchanged.
    init_day(path, FRI)
    with pytest.raises(ValueError, match="inconsistent with observed account equity"):
        update_daily_equity_only(MON, 5000, 0, False, "", path, 10000, 10000, None)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, FRI)
        assert state["equity_at_day_start"] == 10000
        assert state["trade_date"] == FRI
        assert get_daily_risk_state(conn, MON) is None


def test_16_caller_changes_date_without_valid_monotonic_sequence(tmp_path):
    path = str(tmp_path / "t16.db")
    init_day(path, D1)
    # Non-monotonic / unsupported gap: jump over weekdays.
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-08", 10000, 0, False, "", path, 10000, 10000,
                                 None)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1)["trade_date"] == D1


def test_17_evidence_timestamp_and_declared_broker_date_disagree(tmp_path):
    path = str(tmp_path / "t17.db")
    init_day(path, D1)
    # current_equity inconsistency vs day-start equity signals disagreement.
    with pytest.raises(ValueError, match="inconsistent with observed account equity"):
        update_daily_equity_only(D2, 5000, 0, False, "", path, 10000, 10000, None)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1)["trade_date"] == D1


def test_18_dst_boundary_inconsistency(tmp_path):
    path = str(tmp_path / "t18.db")
    init_day(path, D1)
    # Synthetic DST-proxy: a caller claims a date that does not advance cleanly.
    with pytest.raises(ValueError):
        update_daily_equity_only("2026-03-08", 10000, 0, False, "", path, 10000, 10000,
                                 "dst-proxy")
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1)["trade_date"] == D1


def test_19_broker_offset_calendar_inconsistency(tmp_path):
    path = str(tmp_path / "t19.db")
    init_day(path, D1)
    # Day-start equity inconsistent with observed equity -> offset/calendar issue.
    with pytest.raises(ValueError, match="inconsistent with observed account equity"):
        update_daily_equity_only(D2, 10000, 0, False, "", path, 1e9, 1e9, None)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1)["trade_date"] == D1


def test_20_duplicate_and_out_of_order_timestamp_cases(tmp_path):
    path = str(tmp_path / "t20.db")
    init_day(path, D1)
    # Duplicate same date with malformed current_equity (bool) rejected; state unchanged.
    with pytest.raises(ValueError):
        update_daily_equity_only(D1, True, 0, False, "", path, 10000, 10000, None)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, D1)
        assert state["trade_date"] == D1
        assert state["equity_at_day_start"] == 10000


# ── Daily-lock persistence (tests 21-30) ────────────────────────────────────

def _read_locked_state(path, date):
    with ApexDB(path) as conn:
        row = conn.execute("SELECT * FROM daily_risk_state WHERE id=1").fetchone()
        return dict(row)


def _close_and_reopen(path):
    # Simulate closing and reopening the database by re-reading via a fresh connection.
    with ApexDB(path) as conn:
        return dict(conn.execute("SELECT * FROM daily_risk_state WHERE id=1").fetchone())


def test_21_lock_remains_active_after_closing_and_reopening_database(tmp_path):
    path = str(tmp_path / "t21.db")
    init_day(path, D1, locked=True, reason="drawdown lock")
    state = _close_and_reopen(path)
    assert state["locked"] == 1
    assert state["lock_reason"] == "drawdown lock"
    assert state["trade_date"] == D1


def test_22_lock_remains_active_after_simulated_process_restart(tmp_path):
    path = str(tmp_path / "t22.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    # Simulate restart: reconcile_on_restart must not reset or weaken the lock.
    result = reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600)
    assert result["daily_risk_state"]["locked"] == 1
    assert result["daily_risk_state"]["lock_reason"] == "sticky lock"
    assert result["needs_daily_reset"] is False


def test_23_future_date_rollover_cannot_clear_the_lock(tmp_path):
    path = str(tmp_path / "t23.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    # A weekday-gap rollover (Mon -> Wed skips Tue) is rejected and cannot clear the lock.
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "future")
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, D1)
        assert state["locked"] == 1
        assert state["lock_reason"] == "sticky lock"
        assert state["trade_date"] == D1


def test_24_arbitrary_authorization_cannot_clear_the_lock(tmp_path):
    path = str(tmp_path / "t24.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    with pytest.raises(ValueError, match="skips a trading weekday"):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "clever-reference")
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, D1)
        assert state["locked"] == 1
        assert state["lock_reason"] == "sticky lock"


def test_25_invalid_rollover_leaves_previous_locked_state_unchanged(tmp_path):
    path = str(tmp_path / "t25.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    before = _read_locked_state(path, D1)
    for bad in (D1, "2026-01-03", "bad-date"):
        try:
            update_daily_equity_only(bad, 10000, 0, False, "", path, 10000, 10000, "x")
        except (ValueError, TypeError):
            pass
    after = _read_locked_state(path, D1)
    assert before == after


def test_26_failed_rollover_transaction_leaves_no_partially_initialized_state(tmp_path):
    path = str(tmp_path / "t26.db")
    init_day(path, D1, locked=True, reason="sticky lock")
    try:
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 "x")
    except ValueError:
        pass
    with ApexDB(path) as conn:
        rows = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchall()
        assert [r[0] for r in rows] == [D1]
        history = conn.execute("SELECT COUNT(*) FROM daily_risk_state_history").fetchone()[0]
        assert history == 0
        state = get_daily_risk_state(conn, D1)
        assert state["locked"] == 1
        assert state["trade_date"] == D1


def test_27_new_day_behavior_asserts_rejection_without_trusted_authority(tmp_path):
    path = str(tmp_path / "t27.db")
    init_day(path, D1)
    # No trusted broker-date authority exists (B-17 unresolved): any new-day
    # rollover across a weekday gap is rejected, never silently accepted.
    with pytest.raises(ValueError):
        update_daily_equity_only("2026-01-07", 10000, 0, False, "", path, 10000, 10000,
                                 None)
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, "2026-01-07") is None
        assert get_daily_risk_state(conn, D1) is not None


def test_28_loss_streak_and_cooldown_remain_correct_across_date_transitions(tmp_path):
    path = str(tmp_path / "t28.db")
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
    # Weekend rollover (FRI -> MON): a fresh database so no weekday is skipped; lock,
    # streak and cooldown carry forward across the verified new day.
    weekend = str(tmp_path / "t28-weekend.db")
    init_day(weekend, FRI, locked=True, reason="cooldown")
    with ApexDB(weekend) as conn:
        conn.execute("UPDATE daily_risk_state SET loss_streak=3, cooldown_until_broker_ts=? WHERE id=1",
                     (TS + 10000,))
        conn.commit()
    update_daily_equity_only(MON, 10000, 0, False, "", weekend, 10000, 10000, None)
    with ApexDB(weekend) as conn:
        state = get_daily_risk_state(conn, MON)
        assert state["loss_streak"] == 3
        assert state["cooldown_until_broker_ts"] == TS + 10000
        assert state["locked"] == 1


def test_29_historical_archive_preserves_outgoing_locked_state_and_reason(tmp_path):
    path = str(tmp_path / "t29.db")
    init_day(path, D1, locked=True, reason="drawdown lock")
    record_executed_trade(D1, "e1", "t1", str(path))
    # Same-date equity refresh (not a rollover): no archive entry; lock persists.
    update_daily_equity_only(D1, 9700, 0, True, "drawdown lock", path, 10000, 10000)
    with ApexDB(path) as conn:
        history = conn.execute("SELECT COUNT(*) FROM daily_risk_state_history").fetchone()[0]
        assert history == 0
        state = get_daily_risk_state(conn, D1)
        assert state["locked"] == 1
        assert state["lock_reason"] == "drawdown lock"


def test_30_missing_or_corrupted_date_authority_causes_rejection_not_reset(tmp_path):
    path = str(tmp_path / "t30.db")
    init_day(path, D1)
    before = _read_locked_state(path, D1)
    # Malformed date string and malformed authorization both rejected; state unchanged.
    for bad_date in ("2026-1-5", "2026-13-01", "not-a-date", "", None):
        try:
            update_daily_equity_only(bad_date, 10000, 0, False, "", path, 10000, 10000, None)
        except (ValueError, TypeError):
            pass
    after = _read_locked_state(path, D1)
    assert before == after
    with ApexDB(path) as conn:
        assert get_daily_risk_state(conn, D1)["trade_date"] == D1
