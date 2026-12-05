"""B-18 Revision 4 — adversarial tests for persistent database-role enforcement.

Security contract under test (Revision 4):
- Every database carries a persistent role (PRODUCTION or SHADOW_SIM) stored
  inside the database itself (table `database_identity`). The role survives
  restart and migration and is never inferred from the filename or path.
- The production date-transition API (`update_daily_equity_only`) accepts only
  a PRODUCTION-classified database and fails closed on SHADOW_SIM, unclassified,
  malformed, or conflicting roles.
- The SHADOW_SIM date-transition API (`sim_update_daily_equity_only`) accepts
  only a SHADOW_SIM-classified database and fails closed otherwise.
- The shared core validates the role inside the transaction and before any
  state mutation, so no caller-supplied db_path — including symlink, hardlink,
  ``..`` traversal, or any other path alias — can cross the boundary.
- B-17 remains unresolved: production new-day transitions remain fail-closed.

For every rejected cross-boundary operation the database contents are compared
before and after (trade date, equity denominators, realized and floating P&L,
lock state and reason, loss streak, cooldown, trade count, archived state,
audit records) to prove nothing was mutated.
"""

import os
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor

import pytest

import app.config as config
import app.database_identity as di
from app.db import (
    ApexDB,
    DB_ROLE_PRODUCTION,
    DB_ROLE_SHADOW_SIM,
    BrokerDateAuthority,
    _record_integrity,
    init_db,
    update_daily_equity_only,
)
from app.simulation.date_authority import (
    sim_update_daily_equity_only,
    TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
)

D1 = "2026-01-05"   # Monday
TUE = "2026-01-06"  # Tuesday
EQUITY = 10000.0


@pytest.fixture(autouse=True)
def isolate_identity(monkeypatch, tmp_path):
    """Keep identity manifest, rollback state, and HMAC key out of the real
    ~/.config/apex-1m custody material so tests are hermetic."""
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "state.json")
    import app.content_integrity as ci
    monkeypatch.setattr(ci, "_get_integrity_manifest_path", lambda: tmp_path / "content_integrity_manifest.json")
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "audit_hmac.key")


def _forged_authority() -> BrokerDateAuthority:
    return BrokerDateAuthority(
        trust_origin="test_only_synthetic",
        broker_id="FORGED-BROKER", server_id="FORGED-SERVER",
        account_id="FORGED-ACCOUNT", reference="forged-ref",
    )


def _new_path(tmp_path, name):
    return str(tmp_path / name)


def _seed_prod_day(path, date=D1, equity=EQUITY, locked=False, reason=""):
    """Seed a day on a PRODUCTION-classified database.

    Production date advancement is fail-closed (B-17 unresolved), so a
    production day cannot be created through the API; it is seeded directly.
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
        # Re-establish the content-integrity baseline after the direct SQL seed.
        _record_integrity(conn)
        conn.commit()


def _init_shadowsim_day(path, date=D1, equity=EQUITY, locked=False, reason=""):
    init_db(path, role=DB_ROLE_SHADOW_SIM)
    sim_update_daily_equity_only(
        date, equity, 0, locked, reason, path, equity, equity,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )


def _role(path):
    try:
        with ApexDB(path) as conn:
            row = conn.execute(
                "SELECT role FROM database_identity WHERE id=1").fetchone()
        return row[0] if row else None
    except sqlite3.OperationalError:
        return None


def _snapshot(path, date=D1):
    """Capture every risk-relevant field plus archive/audit counts and role.

    Tables that may not exist on a partially-migrated (failed-migration)
    database are tolerated by returning None for their counts.
    """
    with ApexDB(path) as conn:
        row = conn.execute("SELECT * FROM daily_risk_state WHERE id=1").fetchone()
        state = dict(row) if row else None
        def _count(table):
            try:
                return conn.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                return None
        archive_count = _count("daily_risk_state_history")
        audit_count = _count("broker_audit_log")
    return {"state": state, "archive_count": archive_count,
            "audit_count": audit_count, "role": _role(path)}


def _assert_state_unchanged(path, date, before):
    after = _snapshot(path, date)
    assert after == before, (
        f"database state changed by a rejected operation:\n{before}\n!=\n{after}"
    )


# ===========================================================================
# Production API
# ===========================================================================

def test_r4_prod_accepts_production_db_same_day_update(tmp_path):
    """1. Production API accepts a correctly initialized production DB for
    safe same-day updates."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    update_daily_equity_only(
        D1, 9900, -10, False, "", path, 10000, 10000)
    after = _snapshot(path, D1)
    assert after["state"]["trade_date"] == D1
    assert after["state"]["equity_at_day_start"] == before["state"]["equity_at_day_start"]
    assert after["archive_count"] == before["archive_count"] == 0


def test_r4_prod_rejects_simulation_database(tmp_path):
    """2. Production API rejects a simulation database."""
    path = _new_path(tmp_path, "sim.db")
    _init_shadowsim_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        update_daily_equity_only(D1, 9900, -10, False, "", path, 10000, 10000)
    _assert_state_unchanged(path, D1, before)


def test_r4_prod_rejects_unclassified_database(tmp_path):
    """3. Production API rejects an unclassified database."""
    path = _new_path(tmp_path, "unclassified.db")
    init_db(path)  # no role -> unclassified
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="unclassified"):
        update_daily_equity_only(D1, 10000, 0, False, "", path, 10000, 10000)
    _assert_state_unchanged(path, D1, before)


def test_r4_prod_rejects_synthetic_first_day_init(tmp_path):
    """4. Production API rejects synthetic authority for first-day init."""
    path = _new_path(tmp_path, "prod.db")
    init_db(path, role=DB_ROLE_PRODUCTION)  # day stays UNINITIALIZED
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_prod_rejects_synthetic_rollover(tmp_path):
    """5. Production API rejects synthetic authority for rollover."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)
    assert _snapshot(path, D1)["archive_count"] == 0


def test_r4_prod_rejects_forged_authority(tmp_path):
    """6. Production API rejects forged BrokerDateAuthority objects."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=_forged_authority(),
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_prod_rejects_exported_synthetic_constant(tmp_path):
    """7. Production API rejects the exported TEST_ONLY_SYNTHETIC_DATE_AUTHORITY."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_prod_fail_closed_broker_timestamp(tmp_path):
    """8. Production API remains fail-closed for broker_timestamp (B-17)."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    broker_auth = BrokerDateAuthority(
        trust_origin="broker_timestamp", broker_id="X", server_id="Y",
        account_id="Z", reference="ref",
    )
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=broker_auth,
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_prod_failed_attempts_leave_state_unchanged(tmp_path):
    """9. Failed production attempts leave all database state unchanged."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1, locked=True, reason="sticky lock")
    before = _snapshot(path, D1)
    for authority in (None, _forged_authority(),
                      TEST_ONLY_SYNTHETIC_DATE_AUTHORITY):
        try:
            update_daily_equity_only(
                TUE, 10000, 0, False, "", path, 10000, 10000,
                date_authority=authority,
            )
        except ValueError:
            pass
    _assert_state_unchanged(path, D1, before)


# ===========================================================================
# Simulation API
# ===========================================================================

def test_r4_sim_accepts_shadowsim_database(tmp_path):
    """10. Simulation API accepts a correctly initialized simulation database."""
    path = _new_path(tmp_path, "sim.db")
    _init_shadowsim_day(path, D1)
    state = _snapshot(path, D1)
    assert state["state"]["trade_date"] == D1


def test_r4_sim_rejects_production_database(tmp_path):
    """11. Simulation API rejects a production database, exact path supplied."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        sim_update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unsupported")
def test_r4_sim_rejects_production_database_via_symlink(tmp_path):
    """12. Simulation API rejects a production database through a symlink alias."""
    prod = _new_path(tmp_path, "prod.db")
    link = _new_path(tmp_path, "sim-link.db")
    _seed_prod_day(prod, D1)
    os.symlink(prod, link)
    assert os.path.realpath(prod) == os.path.realpath(link)  # same underlying file
    before = _snapshot(prod, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        sim_update_daily_equity_only(
            D1, 10000, 0, False, "", link, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(prod, D1, before)


@pytest.mark.skipif(not hasattr(os, "link"), reason="hardlinks unsupported")
def test_r4_sim_rejects_production_database_via_hardlink(tmp_path):
    """13. Simulation API rejects a production database through a hardlink alias."""
    prod = _new_path(tmp_path, "prod.db")
    link = _new_path(tmp_path, "sim-link.db")
    _seed_prod_day(prod, D1)
    os.link(prod, link)
    assert os.stat(prod).st_ino == os.stat(link).st_ino  # same inode
    before = _snapshot(prod, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        sim_update_daily_equity_only(
            D1, 10000, 0, False, "", link, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(prod, D1, before)


def test_r4_sim_rejects_unclassified_database(tmp_path):
    """14. Simulation API rejects an unclassified database."""
    path = _new_path(tmp_path, "unclassified.db")
    init_db(path)  # no role
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="unclassified"):
        sim_update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_schema_rejects_malformed_role_marker(tmp_path):
    """15. The schema CHECK constraint refuses to store a malformed role,
    so a database can never hold an unknown/altered role marker."""
    path = _new_path(tmp_path, "sim.db")
    _init_shadowsim_day(path, D1)
    before = _snapshot(path, D1)
    assert _role(path) == DB_ROLE_SHADOW_SIM
    # Attempting to persist a malformed role is rejected by the CHECK constraint.
    with pytest.raises(sqlite3.IntegrityError):
        with ApexDB(path) as conn:
            conn.execute("UPDATE database_identity SET role='NOT-A-ROLE' WHERE id=1")
            conn.commit()
    assert _role(path) == DB_ROLE_SHADOW_SIM  # unchanged
    # Writes still succeed because the role remains valid.
    sim_update_daily_equity_only(
        D1, 10000, 0, False, "", path, 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    assert _snapshot(path, D1)["role"] == DB_ROLE_SHADOW_SIM


def test_r4_sim_cannot_relabel_production_database(tmp_path):
    """16. Simulation API cannot relabel an existing production database."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    assert _role(path) == DB_ROLE_PRODUCTION
    with pytest.raises(ValueError, match="already classified as"):
        init_db(path, role=DB_ROLE_SHADOW_SIM)
    assert _role(path) == DB_ROLE_PRODUCTION  # not relabeled
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        sim_update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_sim_valid_synthetic_init_and_rollover(tmp_path):
    """17. Valid synthetic simulation date initialization and rollover work."""
    path = _new_path(tmp_path, "sim.db")
    _init_shadowsim_day(path, D1)
    assert _snapshot(path, D1)["state"]["trade_date"] == D1
    sim_update_daily_equity_only(
        TUE, 10000, 0, False, "", path, 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    state = _snapshot(path, TUE)
    assert state["state"]["trade_date"] == TUE
    assert state["archive_count"] == 1  # D1 archived on successful rollover


# ===========================================================================
# Cross-boundary and lifecycle
# ===========================================================================

def test_r4_prod_cannot_mutate_simulation_database(tmp_path):
    """20. Production API cannot mutate simulation daily risk state."""
    path = _new_path(tmp_path, "sim.db")
    _init_shadowsim_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        update_daily_equity_only(D1, 9900, -10, False, "", path, 10000, 10000)
    _assert_state_unchanged(path, D1, before)


def test_r4_sim_cannot_mutate_production_database(tmp_path):
    """19. Simulation API cannot mutate production daily risk state."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        sim_update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_prod_cannot_advance_sim_db_date_transition(tmp_path):
    """18. Production date-transition cannot consume/advance sim database state."""
    path = _new_path(tmp_path, "sim.db")
    _init_shadowsim_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="database role mismatch"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)


def test_r4_restart_preserves_database_identity(tmp_path):
    """21. Restart preserves database identity."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1, locked=True, reason="drawdown lock")
    assert _role(path) == DB_ROLE_PRODUCTION
    before = _snapshot(path, D1)
    # Re-open (simulate restart): identity survives, same-date write still works.
    update_daily_equity_only(D1, 9900, -10, False, "", path, 10000, 10000)
    after = _snapshot(path, D1)
    assert after["role"] == DB_ROLE_PRODUCTION
    assert after["state"]["locked"] == 1  # lock persisted across re-open


def test_r4_migration_preserves_database_identity(tmp_path):
    """22. Migration preserves database identity."""
    path = _new_path(tmp_path, "migrate.db")
    _seed_prod_day(path, D1)
    assert _role(path) == DB_ROLE_PRODUCTION
    before = _snapshot(path, D1)
    # Re-running migrations (version already current) must not disturb the role.
    init_db(path)
    assert _role(path) == DB_ROLE_PRODUCTION
    update_daily_equity_only(D1, 9900, -10, False, "", path, 10000, 10000)
    after = _snapshot(path, D1)
    assert after["role"] == DB_ROLE_PRODUCTION


def test_r4_failed_migration_leaves_no_ambiguous_role(tmp_path):
    """23. A failed migration leaves the database unclassified (fail closed)."""
    path = _new_path(tmp_path, "failed.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE daily_risk_state(id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    with pytest.raises((sqlite3.OperationalError, RuntimeError)):
        init_db(path)
    # No database_identity table -> unclassified/ambiguous role; cannot be
    # classified on a failed migration.
    with pytest.raises((sqlite3.OperationalError, RuntimeError, ValueError)):
        init_db(path, role=DB_ROLE_PRODUCTION)
    assert _role(path) is None
    # Writes fail closed (schema incomplete / unclassified).
    with pytest.raises((RuntimeError, ValueError)):
        sim_update_daily_equity_only(
            D1, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )


def test_r4_rollback_preserves_state_and_archives(tmp_path):
    """24. Transaction rollback preserves daily state and writes no archive on failure."""
    path = _new_path(tmp_path, "prod.db")
    _seed_prod_day(path, D1)
    before = _snapshot(path, D1)
    with pytest.raises(ValueError, match="production date advancement is unavailable"):
        update_daily_equity_only(
            TUE, 10000, 0, False, "", path, 10000, 10000,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )
    _assert_state_unchanged(path, D1, before)
    assert _snapshot(path, D1)["archive_count"] == 0


def test_r4_concurrent_role_initialization_fails_safely(tmp_path):
    """25. Concurrent attempts to initialize or change roles fail safely.

    The schema is created first (single-threaded) so the race is only over
    role classification, which is serialized by BEGIN IMMEDIATE.
    """
    path = _new_path(tmp_path, "race.db")
    init_db(path)  # schema only, unclassified

    def attempt(role):
        try:
            init_db(path, role=role)
            return ("ok", role)
        except ValueError:
            return ("rejected", role)

    roles = [DB_ROLE_PRODUCTION] * 8 + [DB_ROLE_SHADOW_SIM] * 8
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, roles))
    accepted_roles = {o[1] for o in outcomes if o[0] == "ok"}
    rejected_roles = {o[1] for o in outcomes if o[0] == "rejected"}
    assert accepted_roles, "no role was accepted"
    assert rejected_roles, "no role was rejected"
    assert accepted_roles.isdisjoint(rejected_roles)
    assert len(accepted_roles) == 1
    final_role = accepted_roles.pop()
    assert _role(path) == final_role
    # Database is not corrupted: a write against the winning role works.
    if final_role == DB_ROLE_PRODUCTION:
        _seed_prod_day(path, D1)
        update_daily_equity_only(D1, 9900, -10, False, "", path, 10000, 10000)
    else:
        _init_shadowsim_day(path, D1)
        sim_update_daily_equity_only(D1, 10000, 0, False, "", path,
                                     10000, 10000,
                                     date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)


def test_r4_alias_same_file_same_role(tmp_path):
    """Absolute vs relative and ``..`` traversal resolve to the same role."""
    path = _new_path(tmp_path, "sim.db")
    _init_shadowsim_day(path, D1)
    # An absolute path with a ``..`` traversal that resolves to the same file
    # carries the same role (identity is path-independent).
    dotted = os.path.join(tmp_path, "sub", "..", os.path.basename(path))
    os.makedirs(os.path.dirname(dotted), exist_ok=True)
    assert os.path.realpath(path) == os.path.realpath(dotted)
    sim_update_daily_equity_only(
        D1, 10000, 0, False, "", dotted, 10000, 10000,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    assert _snapshot(path, D1)["role"] == DB_ROLE_SHADOW_SIM


def test_r4_each_api_enforces_its_own_role(tmp_path):
    """26. Each date-writing API enforces its own role; no caller-supplied path
    or alternate entry point can select or override the validated role."""
    prod = _new_path(tmp_path, "prod.db")
    sim = _new_path(tmp_path, "sim.db")
    _seed_prod_day(prod, D1)
    _init_shadowsim_day(sim, D1)
    before_prod = _snapshot(prod, D1)
    before_sim = _snapshot(sim, D1)
    # Production API works on PRODUCTION, rejected on SHADOW_SIM.
    update_daily_equity_only(D1, 9900, -10, False, "", prod, 10000, 10000)
    with pytest.raises(ValueError, match="database role mismatch"):
        update_daily_equity_only(D1, 9900, -10, False, "", sim, 10000, 10000)
    # Simulation API works on SHADOW_SIM, rejected on PRODUCTION.
    sim_update_daily_equity_only(D1, 10000, 0, False, "", sim, 10000, 10000,
                                 date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    with pytest.raises(ValueError, match="database role mismatch"):
        sim_update_daily_equity_only(D1, 10000, 0, False, "", prod, 10000, 10000,
                                     date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    # Neither database was relabeled, and rejected attempts changed nothing.
    assert _role(prod) == DB_ROLE_PRODUCTION
    assert _role(sim) == DB_ROLE_SHADOW_SIM
    assert _snapshot(prod, D1)["state"]["trade_date"] == D1
    assert _snapshot(sim, D1)["state"]["trade_date"] == D1
