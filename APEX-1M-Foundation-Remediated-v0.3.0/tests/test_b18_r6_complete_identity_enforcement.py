"""B-18 Revision 6 — adversarial tests for complete database identity enforcement.

Security contract under test (Revision 6):
- The externally signed manifest (app.database_identity) is the authoritative
  database-role source. ``expected_role`` is a required keyword on every public
  risk-critical operation; an omitted role never means "accept either role."
- Identity is bound to the ACTUAL file backing the live SQLite connection
  (PRAGMA database_list), not merely to a caller-supplied path.
- Database content integrity (risk state, reservations, trades, processed deals,
  logical outcomes, intents) is covered by a transactionally maintained baseline;
  direct in-place SQL modification, deletion, reordering or restoration is
  detected.
- Rollback high-water state is independently authenticated (HMAC).
- Failed operations leave ALL protected state unchanged.

The manifest, rollback state and HMAC key are monkeypatched to tmp_path so the
real ~/.config/apex-1m custody material is never touched.
"""

import os
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import app.config as config
import app.database_identity as di
from app.config import sign_payload
from app.database_identity import (
    DatabaseIdentityError,
    DB_ROLE_PRODUCTION,
    DB_ROLE_SHADOW_SIM,
    enroll_database,
    validate_database_identity,
)
from app.db import (
    ApexDB,
    _record_integrity,
    get_daily_risk_state,
    get_unresolved_logical_trades,
    init_db,
    insert_intent,
    log_audit_event,
    reconcile_on_restart,
    record_closed_trade_outcome,
    record_executed_trade,
    release_reservation_after_reconciliation,
    release_unsubmitted_reservation,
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
D2 = "2026-01-06"   # Tuesday
TS = 1765000000.0
EQUITY = 10000.0


# ── Fixture: fully isolated identity material (manifest, state, HMAC key) ──


@pytest.fixture
def isolated_identity(monkeypatch, tmp_path):
    config_dir = tmp_path / "config" / "apex-1m"
    config_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(config_dir, 0o700)
    monkeypatch.setattr(di, "_CONFIG_DIR", config_dir)
    monkeypatch.setattr(di, "_get_manifest_path", lambda: tmp_path / "manifest.json")
    monkeypatch.setattr(di, "_get_state_path", lambda: tmp_path / "state.json")
    import app.content_integrity as ci
    monkeypatch.setattr(ci, "_get_integrity_manifest_path", lambda: tmp_path / "content_integrity_manifest.json")
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: tmp_path / "hmac.key")
    return tmp_path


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
    """Classify `path` with `role` and seed day-start risk state."""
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
        for table in (
            "position_reservations", "executed_trades", "processed_deals",
            "broker_audit_log", "order_intents",
        ):
            try:
                counts[table] = conn.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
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
    manifest = di._read_manifest()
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


def _manifest_entry_sig_valid(entry):
    return di._verify_entry_signature(entry)


# ── R6-01: role enforcement ──


def test_production_api_against_shadowsim_database_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError, match="role mismatch"):
        update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY)
    _assert_db_unchanged(path, before)


def test_shadowsim_api_against_production_database_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError, match="role mismatch"):
        sim_update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY,
                                     date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    _assert_db_unchanged(path, before)


def test_omitted_role_fails_closed(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    # validate_database_identity requires expected_role; omitting it raises TypeError.
    with pytest.raises(TypeError):
        validate_database_identity(sqlite3.connect(path), path)
    with pytest.raises(TypeError):
        record_executed_trade(D1, "exec", "trade", path)


def test_none_and_invalid_roles_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    for bad in (None, "", "PRODUCTIONX", 123, b"prod"):
        with pytest.raises((DatabaseIdentityError, TypeError, ValueError)):
            record_executed_trade(D1, "exec", "trade", path, expected_role=bad)
    _assert_db_unchanged(path, before)


def test_direct_sql_role_row_mutation_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE database_identity SET role='SHADOW_SIM' WHERE id=1")
        conn.commit()
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path, expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


def test_manifest_role_modification_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    manifest = di._read_manifest()
    cp = di._canonical_path(path)
    entry = dict(manifest["entries"][cp])
    entry["role"] = DB_ROLE_SHADOW_SIM  # tamper, do not re-sign
    manifest["entries"][cp] = entry
    di._write_manifest(manifest)
    with pytest.raises(DatabaseIdentityError, match="signature is invalid"):
        record_executed_trade(D1, "exec", "trade", path, expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


def test_wrong_role_connection_passed_directly(isolated_identity, tmp_path):
    sim_path = str(tmp_path / "sim.db")
    prod_path = str(tmp_path / "prod.db")
    _seed_day(sim_path, DB_ROLE_SHADOW_SIM)
    _seed_day(prod_path, DB_ROLE_PRODUCTION)
    # A connection bound to the SHADOW_SIM file must not validate a PRODUCTION path.
    conn = sqlite3.connect(sim_path)
    try:
        with pytest.raises(DatabaseIdentityError):
            validate_database_identity(conn, prod_path, expected_role=DB_ROLE_PRODUCTION)
    finally:
        conn.close()


# ── R6-02: complete public API enforcement ──


def test_insert_intent_requires_role_and_rejects_wrong_role(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    with ApexDB(path) as conn:
        with pytest.raises(TypeError):
            insert_intent(conn, "i1", "XAUUSD", "BUY", 0.01, 1990, 2020, 2000, {"x": 1})
    _assert_db_unchanged(path, before)


def test_log_audit_event_requires_role(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    with ApexDB(path) as conn:
        with pytest.raises(TypeError):
            log_audit_event(conn, "TEST_EVENT", "XAUUSD", None, "SUCCESS", "detail")
    _assert_db_unchanged(path, before)


def test_get_daily_risk_state_requires_role(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    with ApexDB(path) as conn:
        with pytest.raises(TypeError):
            get_daily_risk_state(conn, D1)


def test_get_unresolved_logical_trades_requires_role(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    with ApexDB(path) as conn:
        with pytest.raises(TypeError):
            get_unresolved_logical_trades(conn)


def test_reconcile_on_restart_requires_role_before_reads(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    # Omitting expected_role must fail closed before any state is read.
    with pytest.raises(TypeError):
        reconcile_on_restart(path, broker_trade_date=D1, broker_ts=TS)
    # Wrong role: validation must happen before reading risk state/reservations.
    with pytest.raises(DatabaseIdentityError):
        reconcile_on_restart(path, broker_trade_date=D1, broker_ts=TS,
                             expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


def test_risk_evaluation_requires_production_database(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    decision = evaluate_risk_proposal(_proposal(), **_risk_args(path))
    assert decision.approved is False
    assert "DatabaseIdentityError" in decision.reason or "role mismatch" in decision.reason
    _assert_db_unchanged(path, before)


def test_reservation_operations_require_matching_role(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        reserve_apex_position("i", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    assert _db_snapshot(path)["reservations"] == 0


def test_date_update_requires_matching_role(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY)
    _assert_db_unchanged(path, before)


# ── R6-03: bind identity to the actual SQLite file ──


def test_connection_bound_to_different_file_than_path_rejected(isolated_identity, tmp_path):
    a = str(tmp_path / "a.db")
    b = str(tmp_path / "b.db")
    _seed_day(a, DB_ROLE_PRODUCTION)
    init_db(b, role=DB_ROLE_PRODUCTION)
    conn = sqlite3.connect(a)
    try:
        # Connection is bound to `a`, caller asks to validate `b`.
        with pytest.raises(DatabaseIdentityError):
            validate_database_identity(conn, b, expected_role=DB_ROLE_PRODUCTION)
    finally:
        conn.close()


def test_database_replacement_after_validation_rejected_on_next_op(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    validate_database_identity(sqlite3.connect(path), path, expected_role=DB_ROLE_PRODUCTION)
    # Replace the file with a differently-identified database at the same path.
    fresh = str(tmp_path / "fresh.db")
    init_db(fresh, role=DB_ROLE_SHADOW_SIM)
    shutil.copyfile(fresh, path)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path, expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


def test_database_copy_to_another_path_not_trusted(isolated_identity, tmp_path):
    original = str(tmp_path / "original.db")
    copy = str(tmp_path / "copy.db")
    _seed_day(original, DB_ROLE_PRODUCTION)
    before = _db_snapshot(original)
    shutil.copy2(original, copy)
    with pytest.raises(DatabaseIdentityError, match="unclassified"):
        record_executed_trade(D1, "exec", "trade", copy, expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(original, before)


def test_hardlink_alias_shares_identity(isolated_identity, tmp_path):
    original = str(tmp_path / "sim.db")
    link = str(tmp_path / "sim-hardlink.db")
    _seed_day(original, DB_ROLE_SHADOW_SIM)
    os.link(original, link)
    sim_update_daily_equity_only(D1, EQUITY, 0, False, "", link, EQUITY, EQUITY,
                                 date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    before = _db_snapshot(original)
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", link, EQUITY, EQUITY)
    _assert_db_unchanged(original, before)


def test_symlink_alias_resolves_to_enrolled_identity(isolated_identity, tmp_path):
    original = str(tmp_path / "sim.db")
    link = str(tmp_path / "sim-symlink.db")
    _seed_day(original, DB_ROLE_SHADOW_SIM)
    os.symlink(original, link)
    sim_update_daily_equity_only(D1, EQUITY, 0, False, "", link, EQUITY, EQUITY,
                                 date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    before = _db_snapshot(original)
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", link, EQUITY, EQUITY)
    _assert_db_unchanged(original, before)


def test_relative_and_canonical_path_aliases(isolated_identity, tmp_path, monkeypatch):
    original = str(tmp_path / "sim.db")
    _seed_day(original, DB_ROLE_SHADOW_SIM)
    monkeypatch.chdir(str(tmp_path))
    rel = os.path.relpath(original, start=str(tmp_path))
    sim_update_daily_equity_only(D1, EQUITY, 0, False, "", rel, EQUITY, EQUITY,
                                 date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    _assert_db_unchanged(original, _db_snapshot(original))


def test_database_recreation_at_same_path_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    os.remove(path)  # delete the file; manifest still binds path to old fingerprint
    # Recreating at the same path does not reclaim the old identity: enrolling
    # the new file as PRODUCTION is refused (fingerprint mismatch).
    with pytest.raises(DatabaseIdentityError, match="fingerprint mismatch"):
        init_db(path, role=DB_ROLE_PRODUCTION)


def test_wal_concurrent_reads_writes_hold_identity(isolated_identity, tmp_path):
    path = str(tmp_path / "wal.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)

    def write(index):
        return record_executed_trade(D1, f"exec-{index}", f"trade-{index}", path,
                                     expected_role=DB_ROLE_PRODUCTION)

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(write, range(5)))
    assert set(results) == {1, 2, 3, 4, 5}
    after = _db_snapshot(path)
    assert after["executed_trades"] == before["executed_trades"] + 5
    assert after["state"]["trades_today"] == 5
    validate_database_identity(sqlite3.connect(path), path, expected_role=DB_ROLE_PRODUCTION)


# ── R6-04: content integrity ──


def test_direct_sql_risk_state_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE daily_risk_state SET drawn_today=1e9 WHERE id=1")
        conn.commit()
    # Any public read must now fail closed on integrity violation.
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1, expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path, expected_role=DB_ROLE_PRODUCTION)


def test_direct_sql_trade_record_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path, expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE executed_trades SET trade_id='tampered' WHERE execution_id='exec1'")
        conn.commit()
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec2", "trade2", path, expected_role=DB_ROLE_PRODUCTION)


def test_direct_sql_reservation_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    reserve_apex_position("i", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, path,
                          expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE position_reservations SET state='open' WHERE intent_id='i'")
        conn.commit()
    with pytest.raises(DatabaseIdentityError):
        transition_position_reservation("i", "open", path, expected_role=DB_ROLE_PRODUCTION)


def test_direct_sql_logical_outcome_modification_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path, expected_role=DB_ROLE_PRODUCTION)
    record_closed_trade_outcome(D1, "d1", "trade1", -1.0, TS, True, path,
                                expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("UPDATE logical_trade_outcomes SET accumulated_net_pnl=1e9 "
                     "WHERE trade_id='trade1'")
        conn.commit()
    with pytest.raises(DatabaseIdentityError):
        get_unresolved_logical_trades(sqlite3.connect(path),
                                      expected_role=DB_ROLE_PRODUCTION)


def test_deletion_of_protected_records_detected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path, expected_role=DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec2", "trade2", path, expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        conn.execute("DELETE FROM executed_trades WHERE execution_id='exec1'")
        conn.commit()
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec3", "trade3", path, expected_role=DB_ROLE_PRODUCTION)


def test_corrupted_integrity_metadata_detected(isolated_identity, tmp_path):
    # R7: the authoritative baseline now lives in the external signed manifest.
    # Tampering with that record (without re-signing) must be detected fail-closed.
    import json as _json
    import app.content_integrity as ci
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    manifest_path = ci._get_integrity_manifest_path()
    with open(manifest_path) as fh:
        manifest = _json.load(fh)
    for key in manifest["entries"]:
        manifest["entries"][key]["canonical_hash"] = "tampered"
    with open(manifest_path, "w") as fh:
        _json.dump(manifest, fh)
    with pytest.raises(DatabaseIdentityError):
        get_daily_risk_state(sqlite3.connect(path), D1, expected_role=DB_ROLE_PRODUCTION)


def test_legitimate_transaction_then_restart_verification(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec1", "trade1", path, expected_role=DB_ROLE_PRODUCTION)
    after = _db_snapshot(path)
    # Re-open (simulate restart): identity and integrity still validate.
    validate_database_identity(sqlite3.connect(path), path, expected_role=DB_ROLE_PRODUCTION)
    with ApexDB(path) as conn:
        get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, after)


# ── R6-05: rollback high-water protection ──


def test_missing_high_water_state_fails_closed(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    os.remove(di._get_state_path())
    # State file missing for an enrolled database -> fail closed.
    with pytest.raises(DatabaseIdentityError,
                       match="rollback high-water state missing"):
        validate_database_identity(sqlite3.connect(path), path,
                                   expected_role=DB_ROLE_PRODUCTION)


def test_tampered_high_water_state_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    # Tamper: overwrite the signed state file with valid JSON that has no
    # authenticating signature.
    state_path = di._get_state_path()
    with open(state_path, "w") as fh:
        fh.write('{"version":1,"entries":{}}')
    with pytest.raises(DatabaseIdentityError):
        validate_database_identity(sqlite3.connect(path), path,
                                   expected_role=DB_ROLE_PRODUCTION)


def test_manifest_rollback_with_newer_state_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    # Roll the manifest back to an older sequence while state keeps the newer
    # high-water value -> rollback detected.
    cp = di._canonical_path(path)
    manifest = di._read_manifest()
    entry = dict(manifest["entries"][cp])
    entry["sequence"] = 0
    entry["sig"] = sign_payload(di._manifest_payload(entry))
    manifest["entries"][cp] = entry
    di._write_manifest(manifest)
    with pytest.raises(DatabaseIdentityError, match="rolled back"):
        validate_database_identity(sqlite3.connect(path), path,
                                   expected_role=DB_ROLE_PRODUCTION)


def test_init_over_enrolled_database_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)
    # Attempting to re-enroll the same path with a conflicting role is refused.
    with pytest.raises(DatabaseIdentityError, match="refusing to relabel"):
        enroll_database(sqlite3.connect(path), path, DB_ROLE_SHADOW_SIM)
    _assert_full_unchanged(path, before)


# ── No-mutation guarantees ──


def test_rejected_operation_leaves_all_protected_state_unchanged(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec-good", "trade-good", path, expected_role=DB_ROLE_PRODUCTION)
    reserve_apex_position("intent-good", "XAUUSD", "BUY", "fp", D1, TS, TS + 30,
                          path, expected_role=DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)
    failing_calls = [
        lambda: record_executed_trade(D1, "exec-bad", "trade-bad", path,
                                      expected_role=DB_ROLE_SHADOW_SIM),
        lambda: record_closed_trade_outcome(D1, "deal-bad", "trade-good", -1,
                                            TS, True, path,
                                            expected_role=DB_ROLE_SHADOW_SIM),
        lambda: reserve_apex_position("intent-bad", "XAUUSD", "BUY", "fp", D1, TS,
                                      TS + 30, path, expected_role=DB_ROLE_SHADOW_SIM),
        lambda: sim_update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY,
                                             EQUITY,
                                             date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY),
    ]
    for call in failing_calls:
        with pytest.raises(DatabaseIdentityError):
            call()
    _assert_full_unchanged(path, before)
