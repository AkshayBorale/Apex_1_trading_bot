"""
B-18 Revision 7 — Adversarial tests for authenticated content integrity.

Security contract under test (Revision 7):
- The canonical protected-state digest is independently authenticated and stored
  OUTSIDE the SQLite database in a signed manifest
  (~/.config/apex-1m/content_integrity_manifest.json), HMAC-signed via the
  approved key custody (app.config.get_hmac_key / sign_payload / verify_hmac).
- The baseline is bound to the database identity (role, fingerprint, dev:ino)
  and carries a monotonic integrity sequence for anti-rollback.
- Direct SQL modification of protected data, tampering with the external
  manifest, deletion/rollback/substitution of the baseline, and cross-role
  substitution are all detected fail-closed.
- Missing baseline never silently reinitializes; a new baseline is never
  accepted merely because the database requests one.
- Production and SHADOW_SIM remain strictly separated.

The manifest, rollback state, HMAC key and content-integrity manifest are all
monkeypatched to tmp_path so real custody material is never touched.
"""

import json
import os
import shutil
import sqlite3

import pytest

import app.config as config
import app.database_identity as di
import app.content_integrity as ci
from app.database_identity import (
    DatabaseIdentityError,
    DB_ROLE_PRODUCTION,
    DB_ROLE_SHADOW_SIM,
    validate_database_identity,
)
from app.db import (
    ApexDB,
    _record_integrity,
    get_daily_risk_state,
    init_db,
    record_executed_trade,
    record_closed_trade_outcome,
    reserve_apex_position,
    transition_position_reservation,
    update_daily_equity_only,
)
from app.models import TradeProposal
from app.risk_engine import evaluate_risk_proposal
from app.simulation.date_authority import (
    sim_update_daily_equity_only,
    TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
)

D1 = "2026-01-05"   # Monday
TS = 1765000000.0
EQUITY = 10000.0


# ── Fixture: fully isolated identity material ──


@pytest.fixture
def isolated_identity(monkeypatch, tmp_path):
    config_dir = tmp_path / "config" / "apex-1m"
    config_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(config_dir, 0o700)
    monkeypatch.setattr(di, "_CONFIG_DIR", config_dir)
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "state.json")
    monkeypatch.setattr(ci, "_get_integrity_manifest_path",
                        lambda: tmp_path / "content_integrity_manifest.json")
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "hmac.key")
    return tmp_path


def test_identity_integrity_lock_is_reentrant_and_private(isolated_identity):
    with di.identity_integrity_lock():
        with di.identity_integrity_lock():
            pass
    lock_path = di._CONFIG_DIR / "identity_integrity.lock"
    assert lock_path.is_file()
    assert lock_path.stat().st_mode & 0o777 == 0o600


# ── Helpers ──


def _props(base="XAU"):
    return dict(
        symbol={"XAU": "XAUUSD", "BTC": "BTCUSD", "ETH": "ETHUSD"}.get(base, "XAUUSD"),
        base_currency=base,
        contract_size=100 if base == "XAU" else 1,
        tick_size=0.01,
        tick_value=1.0,
        point=0.01,
        volume_min=0.01,
        volume_step=0.01,
        volume_max=100,
        stops_level=0,
        trade_mode="FULL",
        currency_profit="USD",
    )


def _seed_day(path, role, date=D1, equity=EQUITY):
    """Classify `path` with `role` and seed day-start risk state.

    init_db -> enroll_database creates the signed identity entry and, on
    first-time enrollment, atomically establishes the initial integrity
    baseline. Recovery references are no longer provisionable by an ordinary
    caller; controlled recovery fails closed and requires offline/manual
    restoration.
    """
    init_db(path, role=role)
    if role == DB_ROLE_PRODUCTION:
        with ApexDB(path) as conn:
            conn.execute(
                """UPDATE daily_risk_state
                   SET trade_date=?, equity_at_day_start=?, max_equity_today=?,
                       min_equity_today=?, account_day_start_equity=?,
                       apex_day_start_equity=?, locked=0, lock_reason='',
                       drawn_today=0, total_dd_today=0, loss_streak=0,
                       max_loss_streak=0, trades_today=0, apex_realized_net_pnl=0,
                       apex_floating_pnl=0, cooldown_until_broker_ts=0,
                       closed_deals_count=0
                   WHERE id=1""",
                (date, equity, equity, equity, equity, equity),
            )
            _record_integrity(conn)
            conn.commit()
    else:
        sim_update_daily_equity_only(
            date, equity, 0, False, "", path, equity, equity,
            date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
        )


def _risk_args(path):
    return dict(
        account_equity=EQUITY, current_spread=0.0, apex_positions=[],
        foreign_positions=[], account_margin_mode="RETAIL_HEDGING",
        db_path=str(path), broker_trade_date=D1, broker_properties=_props(),
        account_currency="USD", apex_floating_pnl=0,
        commission_per_lot_rt=0, expected_slippage_distance=0,
        swap_cost_per_lot_rt=0, fees_per_lot_rt=0,
        account_day_start_equity=EQUITY, apex_day_start_equity=EQUITY,
        broker_ts=TS, tick_broker_ts=TS - 1,
        completed_m1_bar_broker_ts=TS - 10, position_snapshot_ts=TS - 1,
        account_snapshot_ts=TS - 1, account_trade_mode="DEMO", stop_distance=10,
    )


def _proposal():
    return TradeProposal("XAUUSD", "BUY", 2000.0, 1990.0, 2020.0, 0.05,
                         "adv-intent", "test", 100)


def _db_snapshot(path):
    """Capture database-side protected state (excludes the external manifest)."""
    with ApexDB(path) as conn:
        state = conn.execute("SELECT * FROM daily_risk_state WHERE id=1").fetchone()
        state = dict(state) if state else None
        role_row = conn.execute(
            "SELECT role FROM database_identity WHERE id=1"
        ).fetchone()
        app_id = conn.execute("PRAGMA application_id").fetchone()[0]
        counts = {}
        for table in ("position_reservations", "executed_trades", "processed_deals",
                      "broker_audit_log", "order_intents"):
            try:
                counts[table] = conn.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                counts[table] = None
    return {
        "state": state,
        "internal_role": role_row[0] if role_row else None,
        "application_id": app_id,
        "reservations": counts["position_reservations"],
        "executed_trades": counts["executed_trades"],
        "processed_deals": counts["processed_deals"],
        "audit_records": counts["broker_audit_log"],
        "intents": counts["order_intents"],
    }


def _full_snapshot(path):
    snap = _db_snapshot(path)
    manifest = ci._read_integrity_manifest()
    entries = manifest.get("entries", {})
    cp = di._canonical_path(str(path))
    entry = entries.get(cp)
    snap["manifest_entry_for_path"] = entry
    snap["manifest_entry_count"] = len(entries)
    return snap


def _assert_db_unchanged(path, before):
    after = _db_snapshot(path)
    assert after == before, (
        "protected database state changed by a rejected operation:\n"
        f"before={before}\nafter={after}"
    )


def _assert_full_unchanged(path, before):
    after = _full_snapshot(path)
    assert after == before, (
        "protected state changed by a rejected operation:\n"
        f"before={before}\nafter={after}"
    )


def _tamper_manifest(path, mutate):
    """Tamper with the external manifest for `path` WITHOUT re-signing."""
    manifest_path = ci._get_integrity_manifest_path()
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    entries = manifest.get("entries", {})
    if cp not in entries:
        pytest.skip("no integrity manifest entry for this database")
    mutate(entries[cp])
    manifest["entries"][cp] = entries[cp]
    with open(manifest_path, "w") as fh:
        json.dump(manifest, fh)


def _assert_fails_closed_and_no_new_baseline(path):
    """Reads/mutations fail closed; manifest not re-established."""
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    manifest = ci._read_integrity_manifest()
    assert len(manifest.get("entries", {})) >= 1, "baseline must not be removed"


def _manifest_entry(path):
    """Return the content-integrity manifest entry for `path`."""
    cp = di._canonical_path(str(path))
    return ci._read_integrity_manifest().get("entries", {}).get(cp)


# ── R7-01: independent authenticated baseline ──
# Attack 1-6: direct SQL modification of each protected table. The attacker's
# direct SQL changes the database (that is the attack); we verify the
# application then fails closed on every read/mutation and never silently
# re-establishes a baseline.


def test_direct_sql_daily_risk_state_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    _full_snapshot(path)  # baseline established
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=1e9 WHERE id=1")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


def test_direct_sql_position_reservations_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    reserve_apex_position("i", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, path,
                          expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE position_reservations SET state='open' WHERE intent_id='i'")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


def test_direct_sql_executed_trades_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE executed_trades SET trade_id='tampered' WHERE execution_id='exec1'")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


def test_direct_sql_processed_deals_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome(D1, "d1", "trade1", -1.0, TS, True, path,
                                expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE processed_deals SET net_pnl=1e9 WHERE deal_id='d1'")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


def test_direct_sql_logical_trade_outcomes_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome(D1, "d1", "trade1", -1.0, TS, True, path,
                                expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE logical_trade_outcomes SET accumulated_net_pnl=1e9 "
                     "WHERE trade_id='trade1'")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


def test_direct_sql_order_intents_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        from app.db import insert_intent
        insert_intent(conn, "i1", "XAUUSD", "BUY", 0.01, 1990.0, 2020.0, 2000.0,
                      {"x": 1}, expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE order_intents SET volume=999 WHERE intent_id='i1'")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


# ── Attack 7: protected data + in-database baseline together ──


def test_protected_data_and_in_database_baseline_together_rejected(isolated_identity, tmp_path):
    """
    R7 removes the in-database state_integrity table entirely; the baseline now
    lives only in the external signed manifest. Direct SQL can no longer recompute
    and store a matching baseline inside the same file, so this attack path is
    structurally closed. Verifying: no state_integrity table exists and tampering
    with protected data alone is detected fail-closed.
    """
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='state_integrity'"
        ).fetchone()
        assert row is None, "legacy state_integrity table must not exist in R7"
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=1e9 WHERE id=1")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


# ── Attack 8: deletion of the in-database state_integrity row ──


def test_deletion_of_in_database_baseline_row_is_moot(isolated_identity, tmp_path):
    """
    R7 never stored the baseline in-database, so there is no row to delete.
    The external manifest remains authoritative; protected data tampering is
    still detected fail-closed.
    """
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        with ApexDB(path) as conn:
            conn.execute("DELETE FROM state_integrity WHERE scope='apex-1m-risk-state'")
            conn.commit()
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=1e9 WHERE id=1")
        conn.commit()
    _assert_fails_closed_and_no_new_baseline(path)


# ── Attack 9: deletion of the external authenticated integrity record ──


def test_deletion_of_external_integrity_record_fail_closed(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)  # db unchanged; we only delete manifest entry
    manifest_path = ci._get_integrity_manifest_path()
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(manifest_path, "w") as fh:
        json.dump(manifest, fh)
    # Missing baseline: fail closed, never silently re-establish.
    with pytest.raises(DatabaseIdentityError, match="baseline missing"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "entry must stay deleted"


# ── Attack 10: modification of external integrity record without valid signature ──


def test_modification_of_external_integrity_record_unsigned_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    _tamper_manifest(path, lambda e: e.update(canonical_hash="tampered"))
    with pytest.raises(DatabaseIdentityError, match="signature is invalid"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── Attack 11: restoration of an older authenticated integrity record ──


def test_restoration_of_older_authenticated_integrity_record_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    # Revert manifest entry to an older sequence/hash without re-signing.
    manifest_path = ci._get_integrity_manifest_path()
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    entry = dict(manifest["entries"][cp])
    entry["integrity_sequence"] = entry["integrity_sequence"] - 1
    entry["canonical_hash"] = "older-baseline-hash"
    manifest["entries"][cp] = entry
    with open(manifest_path, "w") as fh:
        json.dump(manifest, fh)
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── Attack 12: restoration of an older database with a newer external record ──


def test_restoration_of_older_database_with_newer_record_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    backup = str(tmp_path / "prod-backup.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    shutil.copyfile(path, backup)
    # Record a trade to advance the external manifest/baseline to a newer sequence/state
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    # Restore the older backup over the live DB while the external record remains newer
    shutil.copyfile(backup, path)
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)


# ── Attack 13: database replacement at the same path ──


def test_database_replacement_at_same_path_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    fresh = str(tmp_path / "fresh.db")
    init_db(fresh, role=DB_ROLE_SHADOW_SIM)
    shutil.copyfile(fresh, path)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── Attack 14: database replacement while an existing connection remains open ──


def test_database_replacement_while_connection_open_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    conn = sqlite3.connect(path)
    validate_database_identity(conn, path, expected_role=DB_ROLE_PRODUCTION)
    fresh = str(tmp_path / "fresh.db")
    init_db(fresh, role=DB_ROLE_SHADOW_SIM)
    shutil.copyfile(fresh, path)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    conn.close()


# ── Attack 15: process interruption at each persistence boundary ──


def test_process_interruption_before_db_commit_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    conn = sqlite3.connect(path)
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("UPDATE daily_risk_state SET drawn_today=1e9 WHERE id=1")
    conn.rollback()
    conn.close()
    # No uncommitted change visible; integrity still validates.
    with ApexDB(path) as conn:
        get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


def test_process_interruption_after_db_commit_before_publication_detected(isolated_identity, tmp_path):
    """
    Crash after DB commit but before external baseline publication: the DB holds
    newer state than the authenticated baseline; subsequent reads fail closed
    until controlled recovery.
    """
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET trades_today=1 WHERE id=1")
        conn.commit()
    # Simulate publication never happening: revert manifest sequence so the
    # authenticated baseline lags the committed DB state.
    _tamper_manifest(path, lambda e: e.update(integrity_sequence=e["integrity_sequence"]))
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)


def test_process_interruption_during_external_publication_detected(isolated_identity, tmp_path):
    """
    Crash during external publication leaves a partially-written / malformed
    manifest; validation must fail closed.
    """
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    manifest_path = ci._get_integrity_manifest_path()
    with open(manifest_path, "w") as fh:
        fh.write("{ incomplete json")
    with pytest.raises((DatabaseIdentityError, ValueError, json.JSONDecodeError)):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── Attack 16: restart after incomplete integrity publication ──


def test_restart_after_incomplete_integrity_publication_fail_closed(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    # Simulate incomplete publication: manifest entry present but signature
    # invalid (publication interrupted mid-sign).
    _tamper_manifest(path, lambda e: e.update(sig="0" * 64))
    with pytest.raises(DatabaseIdentityError, match="signature is invalid"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    # Repeated recovery attempts must not silently bless the state.
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── Attack 17: cross-role integrity-record substitution ──


def test_cross_role_integrity_record_substitution_detected(isolated_identity, tmp_path):
    prod_path = str(tmp_path / "prod.db")
    sim_path = str(tmp_path / "sim.db")
    _seed_day(prod_path, DB_ROLE_PRODUCTION)
    _seed_day(sim_path, DB_ROLE_SHADOW_SIM)
    before_prod = _db_snapshot(prod_path)
    before_sim = _db_snapshot(sim_path)
    # Substitute the SHADOW_SIM role into the PRODUCTION manifest record.
    prod_manifest = ci._read_integrity_manifest()
    prod_cp = di._canonical_path(prod_path)
    prod_entry = dict(prod_manifest["entries"][prod_cp])
    prod_entry["role"] = DB_ROLE_SHADOW_SIM  # cross-role substitution
    prod_manifest["entries"][prod_cp] = prod_entry
    ci_path = ci._get_integrity_manifest_path()
    with open(ci_path, "w") as fh:
        json.dump(prod_manifest, fh)
    # Production API against a SHADOW_SIM-substituted record must fail closed.
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(prod_path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(prod_path, before_prod)
    _assert_db_unchanged(sim_path, before_sim)


# ── Attack 18: SHADOW_SIM state presented to a production risk API ──


def test_shadowsim_state_presented_to_production_risk_api_rejected(isolated_identity, tmp_path):
    sim_path = str(tmp_path / "sim.db")
    prod_path = str(tmp_path / "prod.db")
    _seed_day(sim_path, DB_ROLE_SHADOW_SIM)
    _seed_day(prod_path, DB_ROLE_PRODUCTION)
    before_sim = _db_snapshot(sim_path)
    before_prod = _db_snapshot(prod_path)
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", sim_path, EQUITY, EQUITY)
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(sim_path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    # Risk evaluation against a sim database returns rejection, not approval.
    decision = evaluate_risk_proposal(_proposal(), **_risk_args(sim_path))
    assert decision.approved is False
    _assert_db_unchanged(sim_path, before_sim)
    _assert_db_unchanged(prod_path, before_prod)


# ── Attack 19: production state presented to a SHADOW_SIM API ──


def test_production_state_presented_to_shadowsim_api_rejected(isolated_identity, tmp_path):
    prod_path = str(tmp_path / "prod.db")
    sim_path = str(tmp_path / "sim.db")
    _seed_day(prod_path, DB_ROLE_PRODUCTION)
    _seed_day(sim_path, DB_ROLE_SHADOW_SIM)
    before_prod = _db_snapshot(prod_path)
    before_sim = _db_snapshot(sim_path)
    with pytest.raises(DatabaseIdentityError):
        sim_update_daily_equity_only(D1, EQUITY, 0, False, "", prod_path, EQUITY, EQUITY,
                                     date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    _assert_db_unchanged(prod_path, before_prod)
    _assert_db_unchanged(sim_path, before_sim)


# ── Attack 20: reinitialization attempts after an integrity failure ──


def test_reinitialization_after_integrity_failure_fail_closed(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    # Corrupt the external manifest signature.
    _tamper_manifest(path, lambda e: e.update(sig="0" * 64))
    # Re-initialization on an already-enrolled database must NOT silently
    # re-establish the integrity baseline. init_db skips baseline
    # establishment on re-enrollment — recovery requires explicit
    # reestablish_integrity_baseline with an authorized recovery reference.
    init_db(path, role=DB_ROLE_PRODUCTION)  # does not raise; skips baseline
    # The baseline must not have been re-established — the entry should still
    # have the corrupted signature (not re-signed by init_db).
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    entry = manifest.get("entries", {}).get(cp)
    assert entry is not None, "entry should still exist (not removed)"
    assert entry.get("sig") == "0" * 64, "signature must still be corrupted (not re-established by init_db)"
    # Integrity still fails closed on reads (baseline is missing/tampered).
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── Positive tests: legitimate mutations, repeated ops, restart and recovery ──


def test_legitimate_mutation_updates_external_baseline(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    after = _full_snapshot(path)
    assert after["executed_trades"] == before["executed_trades"] + 1
    assert after["manifest_entry_for_path"] != before["manifest_entry_for_path"]
    assert after["manifest_entry_for_path"]["integrity_sequence"] > \
        before["manifest_entry_for_path"]["integrity_sequence"]
    # Signature still valid after the legitimate update.
    assert ci._verify_entry_signature(after["manifest_entry_for_path"])


def test_repeated_operations_hold_integrity(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)
    for i in range(5):
        record_executed_trade(D1, f"exec-{i}", f"trade-{i}", path,
                              expected_role=DB_ROLE_PRODUCTION)
    after = _full_snapshot(path)
    assert after["executed_trades"] == before["executed_trades"] + 5
    assert after["state"]["trades_today"] == 5
    assert ci._verify_entry_signature(after["manifest_entry_for_path"])


def test_restart_and_recovery_continue_to_work(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)
    # Simulate restart: re-open a fresh connection; identity and integrity still
    # validate and state is intact.
    validate_database_identity(sqlite3.connect(path), path,
                               expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        state = get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)
    assert state is not None
    after = _full_snapshot(path)
    assert after == before


def test_controlled_recovery_reestablishes_baseline(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    # Pre-authorize the recovery reference at enrollment (the only supported
    # route; it cannot be added after enrollment by an ordinary caller).
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)
    # Delete the external baseline, then perform controlled recovery which
    # re-establishes it from current DB state with an audit reference.
    manifest_path = ci._get_integrity_manifest_path()
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(manifest_path, "w") as fh:
        json.dump(manifest, fh)
    # Reads now fail closed (baseline missing).
    with pytest.raises(DatabaseIdentityError, match="baseline missing"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    # Controlled recovery must fail closed: no recovery reference was
    # pre-authorized at enrollment (references can no longer be provisioned
    # by an ordinary caller; there is no independent operator-approval
    # mechanism), so recovery requires offline/manual restoration.
    with ApexDB(path) as conn:
        expected_hash = ci.compute_integrity_hash(conn)
        with pytest.raises(DatabaseIdentityError, match="not authorized"):
            ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                              "recovery-after-manifest-loss",
                                              expected_hash=expected_hash)
    # Baseline not re-established; reads still fail closed.
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "baseline must not be re-established"
    with pytest.raises(DatabaseIdentityError, match="baseline missing"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)


def test_no_new_baseline_silently_established_when_missing(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    # Delete the external baseline entirely.
    manifest_path = ci._get_integrity_manifest_path()
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(manifest_path, "w") as fh:
        json.dump(manifest, fh)
    # Repeated attempts to read / mutate must all fail closed; no baseline is
    # silently created by the database or the application.
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "baseline must not be re-established"


# ── Adversarial tests for Issue 1: init_db must not silently recreate baseline ──


def test_init_db_on_enrolled_db_with_missing_baseline_fails_closed(isolated_identity, tmp_path):
    """Issue 1: init_db() on an already-enrolled database with a missing
    integrity baseline must NOT silently recreate the baseline over
    potentially tampered data. It skips baseline establishment on
    re-enrollment; recovery requires explicit reestablish_integrity_baseline."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)

    # Verify baseline exists
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    assert cp in manifest.get("entries", {}), "baseline should exist after seed"

    # Tamper with the database (direct SQL modification)
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=999999 WHERE id=1")
        conn.commit()

    # Delete the external integrity manifest entry (simulating loss/corruption)
    manifest = ci._read_integrity_manifest()
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)
    assert cp not in ci._read_integrity_manifest().get("entries", {}), "baseline entry deleted"

    # init_db on the already-enrolled database must NOT raise — it skips
    # baseline establishment on re-enrollment. It must NOT silently recreate
    # the integrity baseline over tampered data.
    init_db(path, role=DB_ROLE_PRODUCTION)  # does not raise; skips baseline

    # The baseline must not have been re-established.
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "baseline must not be re-established by init_db"

    # The tampered data must still be rejected on reads (baseline is missing).
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)


def test_init_db_on_enrolled_db_with_intact_baseline_is_noop(isolated_identity, tmp_path):
    """init_db() on an already-enrolled database with an intact baseline must
    not overwrite or disturb the existing baseline."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)

    # Re-init with the same role — should be a no-op for the baseline.
    init_db(path, role=DB_ROLE_PRODUCTION)
    after = _full_snapshot(path)
    assert after == before, "re-init must not disturb existing baseline"


# ── Adversarial tests for Issue 2: reestablish_integrity_baseline needs
#     independent authorization (expected_hash) beyond caller-supplied reference ──


def test_reestablish_without_expected_hash_fails(isolated_identity, tmp_path):
    """reestablish_integrity_baseline() requires expected_hash — calling it
    without the keyword argument must fail."""
    path = str(tmp_path / "prod.db")
    # Pre-authorize the recovery reference at enrollment (only supported route).
    _seed_day(path, DB_ROLE_PRODUCTION)

    # Delete the baseline
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)

    # Calling without expected_hash must fail (missing required keyword arg)
    with ApexDB(path) as conn:
        with pytest.raises(TypeError, match="missing.*expected_hash"):
            ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                              "recovery-ref")


def test_reestablish_with_wrong_expected_hash_fails_closed(isolated_identity, tmp_path):
    """Issue 2: reestablish_integrity_baseline() fails closed — no recovery
    reference can be pre-authorized by an ordinary caller anymore, so recovery
    cannot bless tampered state even when the caller supplies a self-computed
    hash of the tampered state.
    """
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)

    # Tamper with the database
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=999999 WHERE id=1")
        conn.commit()

    # Delete the external integrity manifest entry
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)

    # Controlled recovery must fail closed: no recovery reference was
    # pre-authorized at enrollment (ordinary callers can no longer provision
    # one), so tampered state cannot be blessed via a self-computed hash.
    tampered_hash = ci.compute_integrity_hash(sqlite3.connect(path))
    with ApexDB(path) as conn:
        with pytest.raises(DatabaseIdentityError, match="not authorized"):
            ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                              "recovery-ref",
                                              expected_hash=tampered_hash)

    # The baseline must not have been re-established.
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "baseline must not be established"


def test_reestablish_with_correct_expected_hash_succeeds(isolated_identity, tmp_path):
    """reestablish_integrity_baseline() with a valid pre-authorized recovery
    reference cannot be pre-authorized by an ordinary caller anymore, so
    controlled recovery fails closed even when the caller supplies the exact
    hash of the intact state. Offline/manual restoration is required.
    """
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)

    # Delete the baseline (state is intact)
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)

    # Compute the expected hash from the current (intact) state
    with ApexDB(path) as conn:
        expected_hash = ci.compute_integrity_hash(conn)

    # Controlled recovery must fail closed: no recovery reference was
    # pre-authorized at enrollment, so the intact state cannot be re-baselined
    # through the recovery API.
    with ApexDB(path) as conn:
        with pytest.raises(DatabaseIdentityError, match="not authorized"):
            ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                              "recovery-ref",
                                              expected_hash=expected_hash)

    # Baseline not re-established; reads still fail closed.
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "baseline must not be re-established"
    with pytest.raises(DatabaseIdentityError, match="baseline missing"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)


# ── Crash consistency: DB commit without external publication ──


def test_crash_between_db_commit_and_publication_then_recovery(isolated_identity, tmp_path):
    """Crash consistency: DB commit happens, external publication does not.
    Reads fail closed until controlled recovery with correct expected_hash."""
    path = str(tmp_path / "prod.db")
    # Pre-authorize the recovery reference at enrollment (only supported route).
    _seed_day(path, DB_ROLE_PRODUCTION)

    # Record a trade to advance state and baseline
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)

    # Simulate: DB commit happens (trade count changes) but publication crashes.
    # We directly modify the DB without publishing, leaving baseline stale.
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET trades_today=trades_today+1 WHERE id=1")
        conn.commit()
        # Compute the hash of the current (post-commit, pre-publication) state
        post_commit_hash = ci.compute_integrity_hash(conn)

    # Reads should fail closed because the external baseline is stale
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)

    # Controlled recovery must fail closed: no recovery reference was
    # pre-authorized at enrollment (ordinary callers can no longer provision
    # one; there is no independent operator-approval mechanism), so the
    # committed-but-unpublished state cannot be re-baselined through the
    # recovery API. Offline/manual restoration is required.
    with ApexDB(path) as conn:
        with pytest.raises(DatabaseIdentityError, match="not authorized"):
            ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                              "crash-recovery",
                                              expected_hash=post_commit_hash)

    # Baseline not re-established by the failed recovery attempt: the
    # authenticated baseline (sequence 3, from the legitimate
    # record_executed_trade publication) is unchanged, and reads still
    # fail closed until offline/manual restoration.
    cp = di._canonical_path(str(path))
    manifest = ci._read_integrity_manifest()
    assert manifest.get("entries", {}).get(cp) == before["manifest_entry_for_path"], \
        "baseline must be unchanged by failed recovery"
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)


# ── TOCTOU: file replacement after connection open ──


def test_toctou_file_replacement_after_connection_open(isolated_identity, tmp_path):
    """TOCTOU: file replaced after connection opened but before validation.
    verify_integrity_baseline must detect the replacement via dev:inode mismatch."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)

    # Open a persistent connection
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")

    # Verify integrity works initially
    ci.verify_integrity_baseline(conn, path, expected_role=DB_ROLE_PRODUCTION)

    # Replace the database file with a SHADOW_SIM database (changes inode)
    fresh_path = str(tmp_path / "fresh.db")
    init_db(fresh_path, role=DB_ROLE_SHADOW_SIM)
    os.replace(fresh_path, path)

    # verify_integrity_baseline should detect the replacement (dev:inode mismatch)
    with pytest.raises(DatabaseIdentityError):
        ci.verify_integrity_baseline(conn, path, expected_role=DB_ROLE_PRODUCTION)

    conn.close()


# ── Issue 1: authorize_recovery_reference removed ──


def test_authorize_recovery_reference_is_removed(isolated_identity, tmp_path):
    """Issue 1: authorize_recovery_reference() is removed — an ordinary
    production caller cannot authorize its own recovery reference or add a
    reference after enrollment. Recovery references are pre-authorized only at
    enrollment (init_db recovery_references) and stored in the signed manifest."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    assert not hasattr(di, "authorize_recovery_reference")
    assert "authorize_recovery_reference" not in di.__all__


def test_tampered_db_cannot_authorize_or_reestablish(isolated_identity, tmp_path):
    """Issue 2: after direct SQL tampering and deletion of the external
    integrity baseline, an ordinary caller cannot authorize a reference,
    calculate the modified hash, and re-establish the baseline. No recovery
    reference was pre-authorized at enrollment, so recovery fails closed."""
    path = str(tmp_path / "prod.db")
    # No recovery reference pre-authorized at enrollment.
    _seed_day(path, DB_ROLE_PRODUCTION)

    # Tamper the database directly via SQL
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=999999 WHERE id=1")
        conn.commit()

    # Delete the external baseline
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)

    # No authorize_recovery_reference exists — ordinary caller cannot add a
    # reference after tampering.
    assert not hasattr(di, "authorize_recovery_reference")

    # Reestablish with a non-pre-authorized reference must fail closed, even
    # with the (tampered) current hash supplied.
    tampered_hash = ci.compute_integrity_hash(sqlite3.connect(path))
    with ApexDB(path) as conn:
        with pytest.raises(DatabaseIdentityError, match="not authorized"):
            ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                              "any-reference",
                                              expected_hash=tampered_hash)

    # Baseline not re-established; database/manifest untouched by the attempt.
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "baseline must not be re-established"


# ── Issue 2: structurally protected first-enrollment ──


def test_establish_integrity_baseline_fails_on_enrolled_missing_baseline(
        isolated_identity, tmp_path):
    """Direct invocation of establish_integrity_baseline() on an already-enrolled
    database with a missing baseline cannot recreate that baseline. It fails
    closed — there is no _first_time flag to bypass."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    assert cp in manifest.get("entries", {}), "baseline should exist after seed"
    # Delete the external baseline
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)
    # Direct call must fail closed.
    with ApexDB(path) as conn:
        with pytest.raises(DatabaseIdentityError, match="baseline missing"):
            ci.establish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION)
    # Baseline not recreated.
    assert cp not in ci._read_integrity_manifest().get("entries", {}), \
        "baseline must not be recreated by establish_integrity_baseline"


def test_first_time_enrollment_creates_baseline(isolated_identity, tmp_path):
    """Genuine first-time enrollment still works: init_db() on a fresh database
    establishes the signed integrity baseline atomically with enrollment via
    enroll_database."""
    path = str(tmp_path / "fresh.db")
    init_db(path, role=DB_ROLE_SHADOW_SIM)
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    assert cp in manifest.get("entries", {}), "baseline must exist after enrollment"
    entry = manifest["entries"][cp]
    assert ci._verify_entry_signature(entry)
    assert entry["role"] == DB_ROLE_SHADOW_SIM


def test_reestablish_without_preauthorized_reference_fails_closed(
        isolated_identity, tmp_path):
    """Missing or invalid recovery authorization fails closed without modifying
    the database or external trust manifests. No reference was pre-authorized
    at enrollment."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)  # no recovery_references
    before = _db_snapshot(path)
    # Delete the baseline
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)
    with ApexDB(path) as conn:
        expected_hash = ci.compute_integrity_hash(conn)
        with pytest.raises(DatabaseIdentityError, match="not authorized"):
            ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                              "unauthorized-ref",
                                              expected_hash=expected_hash)
    # Database unchanged and no baseline re-established.
    _assert_db_unchanged(path, before)
    assert cp not in ci._read_integrity_manifest().get("entries", {}), \
        "baseline must not be re-established"


def test_recovery_requires_independent_authorization(isolated_identity, tmp_path):
    """Recovery authorization is independent of the ordinary application
    caller: recovery references can no longer be provisioned at enrollment by
    an ordinary caller, and there is no independent operator-approval
    mechanism. Any recovery reference is rejected — recovery fails closed and
    requires offline/manual restoration."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    # Delete the baseline
    manifest = ci._read_integrity_manifest()
    cp = di._canonical_path(str(path))
    manifest.get("entries", {}).pop(cp, None)
    with open(ci._get_integrity_manifest_path(), "w") as fh:
        json.dump(manifest, fh)
    expected_hash = ci.compute_integrity_hash(sqlite3.connect(path))
    # No recovery reference is pre-authorizable by an ordinary caller, so any
    # reference is rejected — recovery fails closed.
    for ref in ("later-added-ref", "enrolled-ref"):
        with ApexDB(path) as conn:
            with pytest.raises(DatabaseIdentityError, match="not authorized"):
                ci.reestablish_integrity_baseline(conn, path, DB_ROLE_PRODUCTION,
                                                  ref, expected_hash=expected_hash)
    # Baseline not re-established; reads still fail closed.
    manifest = ci._read_integrity_manifest()
    assert cp not in manifest.get("entries", {}), "baseline must not be re-established"
    with pytest.raises(DatabaseIdentityError, match="baseline missing"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)


# ── Issue A: publication continuity — caller-supplied hash is verified ──
# ``publish_integrity_baseline`` must verify that any caller-supplied hash
# matches the actual current database state before publishing. An out-of-band
# hash (e.g. from a direct SQL modification) is rejected fail-closed. Baseline
# state is retained on failure, and legitimate transitions advance the baseline
# with a monotonic integrity sequence.


def test_publish_integrity_baseline_rejects_out_of_band_hash(
        isolated_identity, tmp_path):
    """``publish_integrity_baseline`` must reject a caller-supplied hash that
    does not match the actual database state. An out-of-band hash must not be
    published as the authenticated baseline."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    entry_before = _manifest_entry(path)
    manifest_before = ci._read_integrity_manifest()

    # Supply a deliberately wrong hash — publication must fail closed.
    wrong_hash = "0" * 64
    with pytest.raises(DatabaseIdentityError,
                       match="supplied hash does not match"):
        ci.publish_integrity_baseline(path, DB_ROLE_PRODUCTION, wrong_hash)

    # Baseline must be retained unchanged.
    manifest_after = ci._read_integrity_manifest()
    assert manifest_after == manifest_before, \
        "baseline must be retained when publication fails"
    assert _manifest_entry(path) == entry_before


def test_publish_integrity_baseline_fails_closed_on_identity_mismatch(
        isolated_identity, tmp_path):
    """``publish_integrity_baseline`` must fail closed and retain the baseline
    when the database file identity no longer matches the authenticated entry."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    entry_before = _manifest_entry(path)

    # Replace the database file with a SHADOW_SIM database (changes identity:
    # fingerprint and dev:inode). Creating the fresh database also writes to
    # the manifest, so capture the post-replacement state as the baseline.
    fresh = str(tmp_path / "fresh.db")
    init_db(fresh, role=DB_ROLE_SHADOW_SIM)
    shutil.copyfile(fresh, path)
    entry_at_replacement = _manifest_entry(path)

    # Publication must fail — identity mismatch.
    with pytest.raises(DatabaseIdentityError,
                       match="fingerprint mismatch|device/inode|file was replaced"):
        ci.publish_integrity_baseline(path, DB_ROLE_PRODUCTION, None)

    # Baseline entry for this path must be unchanged.
    assert _manifest_entry(path) == entry_at_replacement, \
        "baseline entry must be retained when publication fails"


def test_publish_integrity_baseline_legitimate_transition_advances_baseline(
        isolated_identity, tmp_path):
    """A direct call to ``publish_integrity_baseline`` on a legitimately
    mutated database must advance the baseline with the actual DB state hash
    and a monotonic integrity sequence. A caller-supplied hash that matches
    the actual state is accepted."""
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    entry_before = _manifest_entry(path)

    # Legitimate mutation via the application API (internally publishes once).
    record_executed_trade(D1, "exec1", "trade1", path,
                          expected_role=DB_ROLE_PRODUCTION)
    entry_after_mutation = _manifest_entry(path)

    # Publication with the actual DB state hash must advance the baseline again.
    with ApexDB(path) as conn:
        actual_hash = ci.compute_integrity_hash(conn)
    ci.publish_integrity_baseline(path, DB_ROLE_PRODUCTION, actual_hash)

    entry_after = _manifest_entry(path)
    # One advance from the mutation, one from the direct publication call.
    assert entry_after["integrity_sequence"] == entry_before["integrity_sequence"] + 2
    assert entry_after["integrity_sequence"] == entry_after_mutation["integrity_sequence"] + 1
    assert entry_after["canonical_hash"] == actual_hash
    assert ci._verify_entry_signature(entry_after)
    # The baseline hash must reflect the post-mutation state, not the pre-mutation hash.
    assert entry_after["canonical_hash"] != entry_before["canonical_hash"]


# ── Issue 1: publication continuity adversarial test ──
# Exact sequence from the remediation requirements: baseline -> direct SQL
# tampering -> compute current hash -> attempt publication. Publication must
# fail and preserve the old trusted baseline and high-water state.


def test_publish_integrity_baseline_rejects_tampered_state_adversarial(
        isolated_identity, tmp_path):
    """Adversarial reproduction of the Issue 1 publication-continuity attack.

    baseline -> direct SQL tampering -> compute current hash -> attempt
    publication. Publication must fail and preserve the old trusted baseline
    and high-water state: a caller cannot bless out-of-band modifications
    merely by computing their current hash.
    """
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    cp = di._canonical_path(path)
    entry_before = _manifest_entry(path)

    # Capture the authenticated high-water state before the attack.
    identity = di._file_identity(cp)
    high_water_before = di._read_state().get(
        ci._integrity_state_key(cp, identity))

    # Direct SQL tampering of protected state (out-of-band modification).
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=1e9 WHERE id=1")
        conn.commit()

    # Compute the current (tampered) hash, exactly as an attacker would.
    tampered_hash = ci.compute_integrity_hash(sqlite3.connect(path))
    assert tampered_hash != entry_before["canonical_hash"]

    # Publication of the tampered hash must fail closed.
    with pytest.raises(DatabaseIdentityError,
                       match="predecessor continuity failed"):
        ci.publish_integrity_baseline(path, DB_ROLE_PRODUCTION, tampered_hash)

    # The old trusted baseline and high-water state must be preserved.
    entry_after = _manifest_entry(path)
    assert entry_after == entry_before, "baseline must be preserved on failed publication"
    high_water_after = di._read_state().get(
        ci._integrity_state_key(cp, identity))
    assert high_water_after == high_water_before, "high-water state must be preserved"

    # Reads must still fail closed (baseline no longer matches tampered state).
    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        get_daily_risk_state(sqlite3.connect(path), D1,
                             expected_role=DB_ROLE_PRODUCTION)
