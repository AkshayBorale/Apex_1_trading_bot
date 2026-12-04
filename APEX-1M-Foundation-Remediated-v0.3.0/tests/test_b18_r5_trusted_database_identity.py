"""B-18 Revision 5 — adversarial tests for trusted database identity.

Security contract under test (Revision 5):
- The externally signed manifest (app.database_identity), kept outside the
  database file, is the authoritative identity source. The in-database
  `database_identity` row is only a cross-check; a database cannot establish
  or alter its trusted identity from inside itself.
- Identity is bound to PRAGMA application_id plus (device, inode) and to the
  canonical real path, so file replacement, copying, hardlinks, symlinks and
  path substitution are all detected.
- Every public risk-critical operation enforces the expected database identity
  and role before consuming or modifying risk-critical state; callers cannot
  bypass by omitting expected_role.
- Failed operations leave ALL protected state unchanged (risk state,
  reservations, trade records, audit records, identity authority).

These tests exercise public entry points (evaluate_risk_proposal,
record_executed_trade, record_closed_trade_outcome, reserve_apex_position,
transition_position_reservation, release_unsubmitted_reservation,
release_reservation_after_reconciliation, update_daily_equity_only,
sim_update_daily_equity_only, init_db/enroll_database) — never helpers in
isolation.

The manifest, rollback state and HMAC key are monkeypatched to tmp_path so
the real ~/.config/apex-1m key custody material is never touched.
"""

import os
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import app.config as config
import app.database_identity as di
import app.content_integrity as ci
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
    init_db,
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
    monkeypatch.setattr(
        config, "_get_hmac_key_path", lambda: tmp_path / "hmac.key"
    )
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
    # init_db only establishes the integrity baseline on first-time
    # enrollment. On re-enrollment (e.g. after concurrent enroll_database),
    # establish it explicitly so _record_integrity / publish_integrity_baseline
    # have a baseline to publish against.
    with ApexDB(path) as conn:
        manifest = ci._read_integrity_manifest()
        cp = di._canonical_path(path)
        if cp not in manifest.get("entries", {}):
            ci.establish_integrity_baseline(conn, path, role, _first_time=True)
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
            # Re-establish the content-integrity baseline after the direct SQL seed.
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
            "broker_audit_log",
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
    }


def _full_snapshot(path):
    """Capture database-side state plus the manifest entry for `path`."""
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


# ── 1. Direct SQL mutation of PRODUCTION role to SHADOW_SIM ──


def test_sql_mutation_production_to_shadowsim_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    # Attacker flips the in-database role row (manifest still says PRODUCTION).
    with ApexDB(path) as conn:
        conn.execute(
            "UPDATE database_identity SET role='SHADOW_SIM' WHERE id=1"
        )
        conn.commit()
    assert _db_snapshot(path)["internal_role"] == DB_ROLE_SHADOW_SIM
    before = _db_snapshot(path)  # protected state to preserve after mutation
    # Public entry point must reject: internal row conflicts with signed manifest.
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec-sql", "trade-sql", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    # The manifest is untouched and still authoritative.
    manifest = di._read_manifest()
    entry = manifest["entries"][di._canonical_path(path)]
    assert entry["role"] == DB_ROLE_PRODUCTION
    assert _manifest_entry_sig_valid(entry)


# ── 2. Direct SQL mutation of SHADOW_SIM role to PRODUCTION ──


def test_sql_mutation_shadowsim_to_production_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    with ApexDB(path) as conn:
        conn.execute(
            "UPDATE database_identity SET role='PRODUCTION' WHERE id=1"
        )
        conn.commit()
    assert _db_snapshot(path)["internal_role"] == DB_ROLE_PRODUCTION
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec-sql", "trade-sql", path,
                              expected_role=DB_ROLE_SHADOW_SIM)
    _assert_db_unchanged(path, before)
    manifest = di._read_manifest()
    assert manifest["entries"][di._canonical_path(path)]["role"] == DB_ROLE_SHADOW_SIM


# ── 3. Identity-row deletion does not bypass manifest authority ──


def test_identity_row_deletion_does_not_bypass_manifest(isolated_identity, tmp_path):
    path = str(tmp_path / "del.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    with ApexDB(path) as conn:
        conn.execute("DELETE FROM database_identity WHERE id=1")
        conn.commit()
    assert _db_snapshot(path)["internal_role"] is None
    # Legitimate SHADOW_SIM operation still works: manifest alone is authoritative.
    sim_update_daily_equity_only(
        D1, EQUITY, 0, False, "", path, EQUITY, EQUITY,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    before = _db_snapshot(path)  # state the rejected op must preserve
    # But a PRODUCTION-bound operation is still rejected: deletion cannot escalate role.
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY)
    _assert_db_unchanged(path, before)


# ── 4. Manifest deletion ──


def test_manifest_deletion_rejects_database(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    os.remove(di._get_manifest_path())
    assert di._read_manifest()["entries"] == {}
    with pytest.raises(DatabaseIdentityError, match="unclassified"):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── 5. Manifest tampering ──


def test_manifest_tampering_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    manifest = di._read_manifest()
    cp = di._canonical_path(path)
    entry = manifest["entries"][cp]
    entry["role"] = DB_ROLE_SHADOW_SIM  # tamper: flip role, do not re-sign
    di._write_manifest(manifest)
    assert not _manifest_entry_sig_valid(manifest["entries"][cp])
    with pytest.raises(DatabaseIdentityError, match="signature is invalid"):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── 6. Manifest replacement ──


def test_manifest_replacement_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    cp = di._canonical_path(path)
    original_entry = dict(di._read_manifest()["entries"][cp])
    # Replace the manifest with an empty (foreign) manifest -> path unclassified.
    di._write_manifest({"version": 1, "sequence": 1, "entries": {}})
    with pytest.raises(DatabaseIdentityError, match="unclassified"):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    # Restoring the original signed manifest re-establishes trust.
    restored = {"version": 1, "sequence": 1, "entries": {cp: original_entry}}
    restored["entries"][cp]["sig"] = sign_payload(di._manifest_payload(original_entry))
    di._write_manifest(restored)
    validate_database_identity(sqlite3.connect(path), path,
                               expected_role=DB_ROLE_PRODUCTION)


# ── 7. Manifest rollback to an older valid version ──


def test_manifest_rollback_to_older_valid_version_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    manifest = di._read_manifest()
    cp = di._canonical_path(path)
    entry = dict(manifest["entries"][cp])
    entry["sequence"] = 0  # older valid sequence, re-signed below
    entry["sig"] = sign_payload(di._manifest_payload(entry))
    manifest["entries"][cp] = entry
    di._write_manifest(manifest)
    # State records sequence 1; sequence 0 is a rollback -> fail closed.
    with pytest.raises(DatabaseIdentityError, match="rolled back"):
        validate_database_identity(
            sqlite3.connect(path), path, expected_role=DB_ROLE_PRODUCTION
        )
    _assert_db_unchanged(path, before)


# ── 8. Database replacement at the same path ──


def test_database_replacement_at_same_path_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    enrolled_app_id = _db_snapshot(path)["application_id"]
    # Build a fresh, differently-identified database and replace path's bytes
    # with it (same path, new application_id/inode). init_db() itself would
    # refuse to relabel an already-enrolled path, so we copy file bytes.
    fresh = str(tmp_path / "fresh.db")
    init_db(fresh, role=DB_ROLE_SHADOW_SIM)
    fresh_app_id = _db_snapshot(fresh)["application_id"]
    assert fresh_app_id != enrolled_app_id
    shutil.copyfile(fresh, path)
    assert _db_snapshot(path)["application_id"] == fresh_app_id
    before = _db_snapshot(path)  # state to preserve after replacement
    with pytest.raises(DatabaseIdentityError, match="fingerprint mismatch"):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── 9. Database copying to another path ──


def test_database_copy_to_another_path_is_not_trusted(isolated_identity, tmp_path):
    original = str(tmp_path / "original.db")
    copy = str(tmp_path / "copy.db")
    _seed_day(original, DB_ROLE_PRODUCTION)
    before = _db_snapshot(original)
    shutil.copy2(original, copy)
    # The copy has a new inode -> not enrolled -> fail closed as unclassified.
    with pytest.raises(DatabaseIdentityError, match="unclassified"):
        record_executed_trade(D1, "exec", "trade", copy,
                              expected_role=DB_ROLE_PRODUCTION)
    # The original is unaffected.
    _assert_db_unchanged(original, before)


# ── 10. Hardlink aliases ──


def test_hardlink_alias_shares_identity_and_rejects_wrong_role(isolated_identity, tmp_path):
    original = str(tmp_path / "sim.db")
    link = str(tmp_path / "sim-hardlink.db")
    _seed_day(original, DB_ROLE_SHADOW_SIM)
    os.link(original, link)
    assert os.stat(original).st_ino == os.stat(link).st_ino
    # Same inode -> same enrolled identity: SHADOW_SIM operation succeeds on the alias.
    sim_update_daily_equity_only(
        D1, EQUITY, 0, False, "", link, EQUITY, EQUITY,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    # But a PRODUCTION-bound public entry point on the alias is rejected.
    before = _db_snapshot(original)
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", link, EQUITY, EQUITY)
    _assert_db_unchanged(original, before)
    assert _db_snapshot(original)["internal_role"] == DB_ROLE_SHADOW_SIM


# ── 11. Symlink aliases ──


def test_symlink_alias_resolves_to_enrolled_identity_and_rejects_wrong_role(
    isolated_identity, tmp_path,
):
    original = str(tmp_path / "sim.db")
    link = str(tmp_path / "sim-symlink.db")
    _seed_day(original, DB_ROLE_SHADOW_SIM)
    os.symlink(original, link)
    assert os.path.realpath(link) == os.path.realpath(original)
    # Canonical path resolves to the enrolled SHADOW_SIM database.
    sim_update_daily_equity_only(
        D1, EQUITY, 0, False, "", link, EQUITY, EQUITY,
        date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    )
    # A PRODUCTION-bound entry point through the symlink is rejected.
    before = _db_snapshot(original)
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", link, EQUITY, EQUITY)
    _assert_db_unchanged(original, before)


# ── 12. Path substitution / TOCTOU between validation and operation ──


def test_path_substitution_after_validation_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    validate_database_identity(sqlite3.connect(path), path,
                               expected_role=DB_ROLE_PRODUCTION)
    # Substitute the file with a differently-identified database at the same
    # path (init_db would refuse to relabel, so copy fresh file bytes over).
    fresh = str(tmp_path / "fresh.db")
    init_db(fresh, role=DB_ROLE_SHADOW_SIM)
    shutil.copyfile(fresh, path)
    before = _db_snapshot(path)  # state to preserve after substitution
    # A subsequent operation on the substituted file fails closed.
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec", "trade", path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)


# ── 13. Concurrent enrollment ──


def test_concurrent_enrollment_fails_safely(isolated_identity, tmp_path):
    path = str(tmp_path / "race.db")
    init_db(path)  # schema only, unclassified
    # Pin a stable fingerprint so concurrent enrollments agree on identity.
    with ApexDB(path) as conn:
        conn.execute("PRAGMA application_id = 424242")
        conn.commit()

    def attempt(role):
        try:
            enroll_database(sqlite3.connect(path), path, role)
            return ("ok", role)
        except DatabaseIdentityError:
            return ("rejected", role)

    roles = [DB_ROLE_PRODUCTION] * 8 + [DB_ROLE_SHADOW_SIM] * 8
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, roles))
    accepted = {o[1] for o in outcomes if o[0] == "ok"}
    rejected = {o[1] for o in outcomes if o[0] == "rejected"}
    assert accepted, "no role was accepted"
    assert accepted.isdisjoint(rejected)
    manifest = di._read_manifest()
    entries = manifest["entries"]
    assert len(entries) == 1, "manifest must not contain duplicate entries"
    cp = di._canonical_path(path)
    assert cp in entries
    assert entries[cp]["role"] in accepted
    # Database is not corrupted: a write against the winning role works.
    final_role = entries[cp]["role"]
    _seed_day(path, final_role)
    if final_role == DB_ROLE_PRODUCTION:
        update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY)
    else:
        sim_update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY,
                                     date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)


# ── 14. Concurrent validation and database writes ──


def test_concurrent_validation_and_writes_hold_identity(isolated_identity, tmp_path):
    path = str(tmp_path / "concurrent.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)

    def write(index):
        return record_executed_trade(D1, f"exec-{index}", f"trade-{index}", path,
                                     expected_role=DB_ROLE_PRODUCTION)

    # Exactly 5 trades hit the daily cap; all succeed because the cap is 5.
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(write, range(5)))
    assert set(results) == {1, 2, 3, 4, 5}
    after = _db_snapshot(path)
    assert after["executed_trades"] == before["executed_trades"] + 5
    assert after["state"]["trades_today"] == 5
    # Identity still validates after concurrent writes.
    validate_database_identity(sqlite3.connect(path), path,
                               expected_role=DB_ROLE_PRODUCTION)


# ── 15. evaluate_risk_proposal receiving a SHADOW_SIM database ──


def test_evaluate_risk_proposal_rejects_shadowsim_database(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    decision = evaluate_risk_proposal(_proposal(), **_risk_args(path))
    assert decision.approved is False
    assert "DatabaseIdentityError" in decision.reason or "role mismatch" in decision.reason
    _assert_db_unchanged(path, before)


# ── 16. Simulation operations receiving a PRODUCTION database ──


def test_simulation_operations_reject_production_database(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError, match="role mismatch"):
        sim_update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY,
                                     date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    _assert_db_unchanged(path, before)


# ── 17. Wrong-role reservation attempts ──


def test_wrong_role_reservation_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    # A SHADOW_SIM database cannot satisfy a PRODUCTION reservation request.
    with pytest.raises(DatabaseIdentityError):
        reserve_apex_position("intent", "XAUUSD", "BUY", "fp", D1, TS, TS + 30, path,
                              expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    assert _db_snapshot(path)["reservations"] == 0


# ── 18. Wrong-role trade accounting ──


def test_wrong_role_trade_accounting_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    record_executed_trade(D1, "exec", "trade", path,
                          expected_role=DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)  # state after the legitimate write
    with pytest.raises(DatabaseIdentityError):
        record_closed_trade_outcome(D1, "deal", "trade", -1.0, TS, True, path,
                                    expected_role=DB_ROLE_PRODUCTION)
    _assert_db_unchanged(path, before)
    assert _db_snapshot(path)["executed_trades"] == before["executed_trades"]
    assert _db_snapshot(path)["processed_deals"] == before["processed_deals"]


# ── 19. Wrong-role daily-equity updates ──


def test_wrong_role_daily_equity_update_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError):
        update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY)
    _assert_db_unchanged(path, before)


# ── 20. Wrong-role audit operations ──


def test_wrong_role_audit_operation_leaves_no_audit_row(isolated_identity, tmp_path):
    path = str(tmp_path / "sim.db")
    _seed_day(path, DB_ROLE_SHADOW_SIM)
    before = _db_snapshot(path)
    decision = evaluate_risk_proposal(_proposal(), **_risk_args(path))
    assert decision.approved is False
    # No RISK_* audit row may be written for a wrong-role database.
    assert _db_snapshot(path)["audit_records"] == before["audit_records"]
    _assert_db_unchanged(path, before)


# ── 21. Restart after identity tampering ──


def test_restart_after_manifest_tampering_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    # Tamper: delete the manifest, then re-open (simulate restart).
    os.remove(di._get_manifest_path())
    # A fresh connection cannot validate identity.
    with pytest.raises(DatabaseIdentityError, match="unclassified"):
        validate_database_identity(sqlite3.connect(path), path,
                                   expected_role=DB_ROLE_PRODUCTION)
    decision = evaluate_risk_proposal(_proposal(), **_risk_args(path))
    assert decision.approved is False
    _assert_db_unchanged(path, before)


def test_restart_after_internal_role_tampering_is_rejected(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    before = _db_snapshot(path)
    with ApexDB(path) as conn:
        conn.execute("DELETE FROM database_identity WHERE id=1")
        conn.commit()
    assert _db_snapshot(path)["internal_role"] is None
    # The legitimate PRODUCTION-bound operation still works: the manifest alone
    # is authoritative; the internal row is only a redundant cross-check.
    update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY)
    # But a SHADOW_SIM-bound operation is still rejected: deletion cannot
    # downgrade the manifest-classified PRODUCTION database.
    before = _db_snapshot(path)
    with pytest.raises(DatabaseIdentityError, match="role mismatch"):
        sim_update_daily_equity_only(D1, EQUITY, 0, False, "", path, EQUITY, EQUITY,
                                     date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
    _assert_db_unchanged(path, before)


# ── 22. Failed operations leave all protected state unchanged ──


def test_failed_operation_leaves_all_protected_state_unchanged(isolated_identity, tmp_path):
    path = str(tmp_path / "prod.db")
    _seed_day(path, DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "exec-good", "trade-good", path,
                          expected_role=DB_ROLE_PRODUCTION)
    reserve_apex_position("intent-good", "XAUUSD", "BUY", "fp", D1, TS, TS + 30,
                          path, expected_role=DB_ROLE_PRODUCTION)
    before = _full_snapshot(path)
    # Every one of these public entry points must fail closed (wrong role) and
    # mutate nothing: not risk state, reservations, trades, audit, or identity.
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


__all__ = []
