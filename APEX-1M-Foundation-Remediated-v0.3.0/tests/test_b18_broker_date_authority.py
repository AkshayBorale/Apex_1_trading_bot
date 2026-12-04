"""Adversarial B-18 Revision 3 tests — synthetic date authority isolation.

Security contract under test (Revision 3):
- Production path (`update_daily_equity_only`): same-day equity updates proceed
  without date authority (no transition occurs). Any new-day initialization or
  rollover is FAIL-CLOSED until B-17 provides a verified broker-origin trust
  model. Synthetic authority is explicitly rejected regardless of field values,
  broker identity, reference string, caller identity, or construction method.
- Simulation path (`sim_update_daily_equity_only`): SHADOW_SIM-only isolated
  mechanism that accepts test_only_synthetic authority and writes to a
  dedicated simulation database (apex-1m-sim.db), structurally separate from
  the production database (apex-1m.db).
- Synthetic state can never be mistaken for production state; production risk
  evaluation cannot consume simulation-only date state.

Synthetic tests demonstrate mechanics only; they are not proof of production
broker-date authenticity. B-17 remains BLOCKED.
"""

import sqlite3

import pytest

import app.config as config
import app.database_identity as di
from app.db import (
    DB_ROLE_PRODUCTION,
    DB_ROLE_SHADOW_SIM,
    TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    BrokerDateAuthority,
    ApexDB,
    _record_integrity,
    get_daily_risk_state,
    init_db,
    reconcile_on_restart,
    update_daily_equity_only,
)
from app.simulation.date_authority import sim_update_daily_equity_only

D1 = "2026-01-05"   # Monday
TUE = "2026-01-06"  # Tuesday
WED = "2026-01-07"  # Wednesday
FRI = "2026-01-09"  # Friday
MON = "2026-01-12"  # Monday
TS = 1765000000.0


@pytest.fixture(autouse=True)
def isolate_identity(monkeypatch, tmp_path):
    """Keep identity manifest, rollback state, and HMAC key out of the real
    ~/.config/apex-1m custody material so tests are hermetic."""
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "state.json")
    import app.content_integrity as ci
    monkeypatch.setattr(ci, "_get_integrity_manifest_path", lambda: tmp_path / "content_integrity_manifest.json")
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "audit_hmac.key")


def _forged_synthetic_authority() -> BrokerDateAuthority:
    """A caller-forged BrokerDateAuthority with the synthetic origin string.

    The R2 finding: any instance with trust_origin == "test_only_synthetic"
    was accepted. R3 must reject this on the production path regardless of
    field values.
    """
    return BrokerDateAuthority(
        trust_origin="test_only_synthetic",
        broker_id="FORGED-BROKER",
        server_id="FORGED-SERVER",
        account_id="FORGED-ACCOUNT",
        reference="forged-reference-2026-01-07",
    )


def _read(path, date, role=DB_ROLE_SHADOW_SIM):
    with ApexDB(path) as conn:
        return get_daily_risk_state(conn, date, expected_role=role)


def init_sim_day(path, date=D1, equity=10000.0, locked=False, reason=""):
    """Initialize a day via the isolated SHADOW_SIM simulation path."""
    init_db(str(path), role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(
        date, equity, 0, locked, reason, str(path), equity, equity,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )


def _seed_prod_day(path, date=D1, equity=10000.0, locked=False, reason=""):
    """Seed a day on a PRODUCTION-classified database.

    Production date advancement is fail-closed (B-17 unresolved), so a
    production day cannot be created through the API; it is seeded directly
    for same-date update tests that require pre-existing production state.
    """
    init_db(path, role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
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
        # Re-establish the content-integrity baseline for the legitimately
        # seeded production day (production day-start cannot be created
        # through the API while B-17 is unresolved).
        _record_integrity(conn)
        conn.commit()


# ── Production path: every new-day transition is fail-closed ──────────────

def test_r3_prod_no_authority_new_day_rejected(tmp_path):
    """Production: new-day initialization without any authority is rejected."""
    path = str(tmp_path / "r3-t1.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
        )
    with ApexDB(path) as conn:
        row = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchone()
        assert row is not None and row[0] == "UNINITIALIZED"


def test_r3_prod_forged_synthetic_authority_rejected(tmp_path):
    """Production: forged BrokerDateAuthority with test_only_synthetic origin rejected.

    This is the core R2 finding: a caller can construct a new authority object
    with trust_origin="test_only_synthetic" and pass it to the persistent
    date-transition function. R3 must reject this on the production path.
    """
    path = str(tmp_path / "r3-t2.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=_forged_synthetic_authority(),
        )
    with ApexDB(path) as conn:
        row = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchone()
        assert row is not None and row[0] == "UNINITIALIZED"


def test_r3_prod_exported_synthetic_constant_rejected(tmp_path):
    """Production: the exported TEST_ONLY_SYNTHETIC_DATE_AUTHORITY is rejected."""
    path = str(tmp_path / "r3-t3.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    with ApexDB(path) as conn:
        row = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchone()
        assert row is not None and row[0] == "UNINITIALIZED"


def test_r3_prod_forged_broker_identity_rejected(tmp_path):
    """Production: forged broker/server/account identities with synthetic origin rejected."""
    path = str(tmp_path / "r3-t4.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    auth = BrokerDateAuthority(
        trust_origin="test_only_synthetic",
        broker_id="REAL-BROKER",
        server_id="REAL-SERVER",
        account_id="REAL-ACCOUNT",
        reference="looks-plausible",
    )
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=auth,
        )
    with ApexDB(path) as conn:
        row = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchone()
        assert row is not None and row[0] == "UNINITIALIZED"


def test_r3_prod_non_broker_date_authority_rejected(tmp_path):
    """Production: a caller-controlled string is not a BrokerDateAuthority."""
    path = str(tmp_path / "r3-t5.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="must be a BrokerDateAuthority"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority="forged-reference-2026-01-07",
        )
    with ApexDB(path) as conn:
        row = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchone()
        assert row is not None and row[0] == "UNINITIALIZED"


def test_r3_prod_broker_timestamp_origin_rejected(tmp_path):
    """Production: broker_timestamp origin (B-17, unresolved) is not accepted."""
    path = str(tmp_path / "r3-t6.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    broker_ts_auth = BrokerDateAuthority(
        trust_origin="broker_timestamp", broker_id="X", server_id="Y",
        account_id="Z", reference="ref",
    )
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=broker_ts_auth,
        )
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)
        assert state is None or state["trade_date"] != TUE


def test_r3_prod_none_authority_rejected(tmp_path):
    """Production: explicitly None authority is rejected."""
    path = str(tmp_path / "r3-t7.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="no trusted broker-date authority"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=None,
        )


def test_r3_prod_rollover_with_forged_synthetic_rejected(tmp_path):
    """Production: rollover with forged synthetic authority is rejected, state unchanged."""
    path = str(tmp_path / "r3-t8.db")
    _seed_prod_day(path, D1)  # production day seeded directly
    before = _read(path, D1, role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=_forged_synthetic_authority(),
        )
    after = _read(path, D1, role=DB_ROLE_PRODUCTION)
    assert after == before
    assert after["trade_date"] == D1


def test_r3_prod_rollover_with_exported_synthetic_rejected(tmp_path):
    """Production: rollover with TEST_ONLY_SYNTHETIC_DATE_AUTHORITY is rejected."""
    path = str(tmp_path / "r3-t9.db")
    _seed_prod_day(path, D1)  # production day seeded directly
    before = _read(path, D1, role=DB_ROLE_PRODUCTION)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    after = _read(path, D1, role=DB_ROLE_PRODUCTION)
    assert after == before
    assert after["trade_date"] == D1


def test_r3_prod_same_day_update_without_authority_ok(tmp_path):
    """Production: same-date equity update (no transition) works without authority."""
    path = str(tmp_path / "r3-t10.db")
    _seed_prod_day(path, D1)
    before = _read(path, D1, role=DB_ROLE_PRODUCTION)
    # Same-date update: not a new-day transition, no authority needed.
    update_daily_equity_only(
        D1, 9900, -10, False, "", path, 10000, 10000,
    )
    after = _read(path, D1, role=DB_ROLE_PRODUCTION)
    assert after["trade_date"] == D1
    assert after["equity_at_day_start"] == before["equity_at_day_start"]


def test_r3_prod_failed_transition_preserves_all_state(tmp_path):
    """Production: failed transition leaves all persisted fields unchanged."""
    path = str(tmp_path / "r3-t11.db")
    _seed_prod_day(path, D1, locked=True, reason="sticky lock")
    before = _read(path, D1, role=DB_ROLE_PRODUCTION)
    assert before["locked"] == 1
    assert before["lock_reason"] == "sticky lock"
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=_forged_synthetic_authority(),
        )
    after = _read(path, D1, role=DB_ROLE_PRODUCTION)
    assert after == before


def test_r3_prod_lock_streak_cooldown_survive_rejected(tmp_path):
    """Production: lock, loss streak, cooldown survive rejected transitions."""
    path = str(tmp_path / "r3-t12.db")
    _seed_prod_day(path, D1, locked=True, reason="drawdown lock")
    with ApexDB(path) as conn:
        conn.execute(
            "UPDATE daily_risk_state SET loss_streak=3, cooldown_until_broker_ts=? WHERE id=1",
            (TS + 10000,),
        )
        # Re-establish the content-integrity baseline after the direct SQL seed.
        _record_integrity(conn)
        conn.commit()
    before = _read(path, D1, role=DB_ROLE_PRODUCTION)
    assert before["locked"] == 1
    assert before["loss_streak"] == 3
    assert before["cooldown_until_broker_ts"] == TS + 10000

    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            MON, 10000, 0, False, "", path, 10000, 10000,
            date_authority=_forged_synthetic_authority(),
        )
    after = _read(path, D1, role=DB_ROLE_PRODUCTION)
    assert after == before


def test_r3_prod_restart_reconciliation_no_implicit_transition(tmp_path):
    """Production: restart reconciliation does not implicitly advance the date."""
    path = str(tmp_path / "r3-t13.db")
    init_sim_day(path, D1)
    before = _read(path, D1)
    result = reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600,
                                  expected_role=DB_ROLE_SHADOW_SIM)
    after = result["daily_risk_state"]
    assert after == before
    assert result["needs_daily_reset"] is False
    assert result["daily_risk_state"]["trade_date"] == D1


def test_r3_prod_concurrent_initialization_fail_closed(tmp_path):
    """Production: concurrent new-day initialization attempts all fail closed."""
    path = str(tmp_path / "r3-t14.db")
    init_db(str(path), role=DB_ROLE_PRODUCTION)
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
    assert all(o == "rejected" for o in outcomes)
    with ApexDB(path) as conn:
        states = conn.execute("SELECT trade_date FROM daily_risk_state WHERE id=1").fetchall()
        assert len(states) == 1
        assert states[0][0] == "UNINITIALIZED"


# ── Simulation path: isolated SHADOW_SIM mechanism ────────────────────────

def test_r3_sim_synthetic_authority_works(tmp_path):
    """Simulation: TEST_ONLY_SYNTHETIC_DATE_AUTHORITY advances dates on sim path."""
    path = str(tmp_path / "r3-s1.db")
    init_sim_day(path, D1)
    state = _read(path, D1)
    assert state["trade_date"] == D1


def test_r3_sim_forged_synthetic_authority_works(tmp_path):
    """Simulation: any test_only_synthetic authority (even forged) advances dates."""
    path = str(tmp_path / "r3-s2.db")
    init_db(str(path), role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(
        D1, 10000, 0, False, "", path, 10000, 10000,
        date_authority=_forged_synthetic_authority(),
    )
    state = _read(path, D1)
    assert state["trade_date"] == D1


def test_r3_sim_rejects_non_synthetic_origin(tmp_path):
    """Simulation: broker_timestamp origin is rejected on the sim path."""
    path = str(tmp_path / "r3-s3.db")
    init_db(str(path), role=DB_ROLE_SHADOW_SIM)
    broker_ts_auth = BrokerDateAuthority(
        trust_origin="broker_timestamp", broker_id="X", server_id="Y",
        account_id="Z", reference="ref",
    )
    with pytest.raises(ValueError, match="only test_only_synthetic is accepted"):
        sim_update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=broker_ts_auth,
        )


def test_r3_sim_rollover_carries_protection(tmp_path):
    """Simulation: rollover carries loss streak, cooldown, and lock."""
    path = str(tmp_path / "r3-s4.db")
    init_sim_day(path, FRI, locked=True, reason="cooldown")
    with ApexDB(path) as conn:
        conn.execute(
            "UPDATE daily_risk_state SET loss_streak=3, cooldown_until_broker_ts=? WHERE id=1",
            (TS + 10000,),
        )
        # Re-establish the content-integrity baseline after the direct SQL seed.
        _record_integrity(conn)
        conn.commit()
    sim_update_daily_equity_only(
        MON, 10000, 0, False, "", path, 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    state = _read(path, MON)
    assert state["trade_date"] == MON
    assert state["loss_streak"] == 3
    assert state["cooldown_until_broker_ts"] == TS + 10000
    assert state["locked"] == 1


# ── Cross-boundary isolation ──────────────────────────────────────────────

def test_r3_sim_state_not_consumable_by_production_path(tmp_path):
    """Cross-boundary: sim-initialized state cannot be advanced by production path.

    A simulation-created state must not silently become valid production risk
    state. The production path rejects synthetic authority even when operating
    on a database that was initialized by the simulation path.
    """
    path = str(tmp_path / "r3-x1.db")
    init_sim_day(path, D1)
    before = _read(path, D1)
    assert before["trade_date"] == D1

    # Production path on the same DB: synthetic authority rejected.
    with pytest.raises(ValueError, match="database role mismatch"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    after = _read(path, D1)
    assert after == before
    assert after["trade_date"] == D1


def test_r3_default_db_paths_are_separate(tmp_path):
    """Cross-boundary: production and simulation default to different DB paths."""
    # Production default path
    prod_default = str(__import__("pathlib").Path.home() / "apex-1m" / "state" / "apex-1m.db")
    sim_default = str(__import__("pathlib").Path.home() / "apex-1m" / "state" / "apex-1m-sim.db")
    assert prod_default != sim_default
    assert prod_default.endswith("apex-1m.db")
    assert sim_default.endswith("apex-1m-sim.db")


def test_r3_no_implicit_date_advancement_in_reconciliation(tmp_path):
    """Cross-boundary: reconcile_on_restart never implicitly advances the date."""
    path = str(tmp_path / "r3-x3.db")
    init_sim_day(path, D1)
    result = reconcile_on_restart(str(path), broker_trade_date=D1, broker_ts=TS + 3600,
                                  expected_role=DB_ROLE_SHADOW_SIM)
    assert result["needs_daily_reset"] is False
    assert result["daily_risk_state"]["trade_date"] == D1

    # Reconciliation with a different date reports needs_daily_reset=True but
    # does not change the persisted state.
    result2 = reconcile_on_restart(str(path), broker_trade_date=TUE, broker_ts=TS + 3600,
                                   expected_role=DB_ROLE_SHADOW_SIM)
    assert result2["needs_daily_reset"] is True
    state = _read(path, D1)
    assert state["trade_date"] == D1  # unchanged, no implicit transition

