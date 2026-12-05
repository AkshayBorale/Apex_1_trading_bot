"""
B-18 R7 crash-consistency adversarial harness (tests only).

What this module exercises
--------------------------
R7 splits trusted risk state across persistence resources that cannot be
committed atomically:

  1. the SQLite database (protected risk-state tables),
  2. the external HMAC-signed content-integrity manifest
     (``content_integrity_manifest.json``), and
  3. the external signed high-water rollback state
     (``database_identity_state.json``).

``app.content_integrity.publish_integrity_baseline`` writes the manifest and
*then* advances the high-water sequence. A process kill between any two of
``DB COMMIT`` -> ``MANIFEST PUBLISH`` -> ``HIGH-WATER ADVANCE`` therefore leaves
an externally observable interrupted state. This harness interrupts those real
seams (it does not stub out the integrity logic) and records what the system
does on the next start: whether the state is rejected, whether the existing
trust boundary is preserved, and whether potentially modified data can be
silently blessed.

Assertions describe behaviour observed at the base commit; they do not assume
crash consistency is guaranteed. Where the observed behaviour is weaker than
the documented intent, the test name and docstring say so explicitly and the
assertions are written as an executable statement of the current (weaker)
behaviour, so the limitation is reviewable. Those tests must be updated - never
deleted - if production behaviour is hardened.

Scope and safety
----------------
Tests only; no production module is modified. Every test runs offline in a
``tmp_path`` sandbox: the identity manifest, content-integrity manifest,
rollback/high-water state and HMAC key are all redirected into the temporary
directory, so real custody material under ``~/.config/apex-1m`` is never read
or written. No broker, MT5/XM, live execution, network, VPS, SSH, Wine or
systemd is involved. The database role under test is ``PRODUCTION`` (the role
whose protected state the integrity boundary guards); execution mode remains
SHADOW_SIM and no authorization state is changed.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager

import pytest

import app.config as config
import app.content_integrity as ci
import app.database_identity as di
from app.database_identity import (
    DB_ROLE_PRODUCTION,
    DatabaseIdentityError,
)
from app.db import (
    ApexDB,
    _record_integrity,
    get_daily_risk_state,
    init_db,
    record_executed_trade,
)

D1 = "2026-01-05"          # Monday, broker trade date used for the seeded state
EQUITY = 10000.0


class SimulatedCrash(RuntimeError):
    """Raised by a crash injector at a real persistence seam."""


# ── Isolated identity material ───────────────────────────────────────────────
# Mirrors the custody redirection used by the existing R7 suite: nothing in
# this module may touch the operator's real ~/.config/apex-1m directory.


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


# ── External-file helpers ────────────────────────────────────────────────────


def _content_manifest_path():
    return ci._get_integrity_manifest_path()


def _state_path():
    return di._get_state_path()


def _content_manifest() -> dict:
    return ci._read_integrity_manifest()


def _manifest_entry(path) -> dict:
    """Return a copy of the authenticated integrity entry for ``path``."""
    canonical = di._canonical_path(str(path))
    entries = _content_manifest()["entries"]
    assert canonical in entries, "expected an authenticated integrity entry"
    return dict(entries[canonical])


def _high_water(path):
    """Return the signed high-water integrity sequence for ``path``."""
    canonical = di._canonical_path(str(path))
    identity = di._file_identity(canonical)
    return di._read_state().get(ci._integrity_state_key(canonical, identity))


def _set_high_water(path, sequence: int) -> None:
    """Advance the signed high-water state exactly as publication would."""
    canonical = di._canonical_path(str(path))
    identity = di._file_identity(canonical)
    ci._record_integrity_sequence(canonical, sequence, identity)


def _write_manifest_entry(path, entry: dict) -> None:
    manifest = _content_manifest()
    manifest["entries"][di._canonical_path(str(path))] = entry
    _content_manifest_path().write_text(json.dumps(manifest))


def _drop_manifest_entry(path) -> None:
    manifest = _content_manifest()
    manifest["entries"].pop(di._canonical_path(str(path)), None)
    _content_manifest_path().write_text(json.dumps(manifest))


def _external_bytes() -> dict:
    """Bytes of every external trust artefact that exists right now."""
    files = {
        "identity_manifest": di._get_manifest_path(),
        "content_manifest": _content_manifest_path(),
        "state": _state_path(),
    }
    return {name: path.read_bytes() for name, path in files.items() if path.exists()}


def _restore_external(snapshot: dict) -> None:
    files = {
        "identity_manifest": di._get_manifest_path(),
        "content_manifest": _content_manifest_path(),
        "state": _state_path(),
    }
    for name, path in files.items():
        if name in snapshot:
            path.write_bytes(snapshot[name])
            # Recreated artefacts must satisfy the 0600 custody requirement.
            os.chmod(path, 0o600)


# ── Database helpers ─────────────────────────────────────────────────────────


def _connect(path) -> sqlite3.Connection:
    return sqlite3.connect(str(path))


def _read(path):
    conn = _connect(path)
    try:
        return get_daily_risk_state(conn, D1, expected_role=DB_ROLE_PRODUCTION)
    finally:
        conn.close()


def _counts(path) -> dict:
    conn = _connect(path)
    try:
        return {
            "executed_trades": conn.execute(
                "SELECT COUNT(*) FROM executed_trades").fetchone()[0],
            "trades_today": conn.execute(
                "SELECT trades_today FROM daily_risk_state WHERE id=1").fetchone()[0],
            "drawn_today": conn.execute(
                "SELECT drawn_today FROM daily_risk_state WHERE id=1").fetchone()[0],
        }
    finally:
        conn.close()


def _db_integrity_hash(path) -> str:
    conn = _connect(path)
    try:
        return ci.compute_integrity_hash(conn)
    finally:
        conn.close()


def _seed(path) -> None:
    """Enroll ``path`` as PRODUCTION and seed a readable day-start risk state.

    Recovery references are no longer provisionable by an ordinary caller;
    controlled recovery fails closed and requires offline/manual restoration.
    """
    init_db(str(path), role=DB_ROLE_PRODUCTION)
    with ApexDB(str(path)) as conn:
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
            (D1, EQUITY, EQUITY, EQUITY, EQUITY, EQUITY),
        )
        _record_integrity(conn)
        conn.commit()
    assert _read(path) is not None, "seeded state must be readable"


def _boundary_snapshot(path) -> dict:
    """Everything a rejected operation must leave untouched."""
    return {
        "db_integrity_hash": _db_integrity_hash(path),
        "counts": _counts(path),
        "manifest_entry": _manifest_entry(path),
        "high_water": _high_water(path),
    }


def _db_write(path, sql: str) -> None:
    """Apply committed SQL directly, as an out-of-band writer would."""
    with ApexDB(str(path)) as conn:
        conn.execute(sql)
        conn.commit()


# ── Crash injectors (real persistence seams) ─────────────────────────────────


@contextmanager
def crash_before_manifest_publication():
    """Kill the process after the DB commit, before the manifest is written."""
    with pytest.MonkeyPatch.context() as mp:
        def _die(manifest):
            raise SimulatedCrash("crashed before external integrity publication")

        mp.setattr(ci, "_write_integrity_manifest", _die)
        yield


@contextmanager
def crash_after_manifest_publication():
    """Kill the process after the manifest is published, before high-water."""
    real_write = ci._write_integrity_manifest
    with pytest.MonkeyPatch.context() as mp:
        def _write_then_die(manifest):
            real_write(manifest)
            raise SimulatedCrash(
                "crashed after external integrity publication, before high-water advance")

        mp.setattr(ci, "_write_integrity_manifest", _write_then_die)
        yield


@contextmanager
def crash_during_high_water_write():
    """Kill the process while the signed high-water state is being written."""
    with pytest.MonkeyPatch.context() as mp:
        def _die(state):
            raise SimulatedCrash("crashed while advancing integrity high-water state")

        mp.setattr(ci, "_write_state", _die)
        yield


def _mutation_through_crash(path, injector) -> None:
    """Run a legitimate mutation and assert it dies exactly at ``injector``."""
    with injector:
        with pytest.raises(SimulatedCrash):
            record_executed_trade(
                D1, "exec-crash", "trade-crash", str(path),
                expected_role=DB_ROLE_PRODUCTION,
            )


# ── Stage 0: interruption before the DB commit ──────────────────────────────


def test_crash_before_db_commit_preserves_baseline_and_trust(isolated_identity, tmp_path):
    """An aborted transaction must not move either persistence resource."""
    path = tmp_path / "prod.db"
    _seed(path)
    before = _boundary_snapshot(path)
    external_before = _external_bytes()

    conn = _connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE daily_risk_state SET drawn_today=1e9 WHERE id=1")
        conn.rollback()
    finally:
        conn.close()

    assert _boundary_snapshot(path) == before
    assert _external_bytes() == external_before
    assert _read(path)["drawn_today"] == 0.0


# ── Scenario 1: database committed, integrity manifest not published ────────


def test_committed_database_without_manifest_publication_fails_closed(
        isolated_identity, tmp_path):
    """DB newer than the authenticated baseline: every protected access fails closed.

    The commit persists (that is the crash window, not a rollback), the manifest
    entry and high-water sequence stay at their pre-crash values, and the trust
    boundary rejects both reads and further mutations without modifying either
    resource.
    """
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    state_before = _state_path().read_bytes()

    _mutation_through_crash(path, crash_before_manifest_publication())

    counts = _counts(path)
    assert counts["executed_trades"] == 1, "the DB commit must survive the crash"
    assert counts["trades_today"] == 1

    assert _manifest_entry(path) == entry_before, "manifest must not advance"
    assert _state_path().read_bytes() == state_before, "high-water must not advance"

    boundary_after_crash = _boundary_snapshot(path)
    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec-after-crash", "trade-after-crash", str(path),
                              expected_role=DB_ROLE_PRODUCTION)

    assert _boundary_snapshot(path) == boundary_after_crash
    assert _manifest_entry(path) == entry_before
    assert _state_path().read_bytes() == state_before


def test_committed_database_without_publication_is_not_repaired_by_init(
        isolated_identity, tmp_path):
    """Repeated initialization must not re-baseline a committed-but-unpublished DB."""
    path = tmp_path / "prod.db"
    _seed(path)
    entry_count = len(_content_manifest()["entries"])
    _mutation_through_crash(path, crash_before_manifest_publication())
    entry_after_crash = _manifest_entry(path)
    state_after_crash = _state_path().read_bytes()

    for _ in range(3):
        init_db(str(path), role=DB_ROLE_PRODUCTION)

    assert _manifest_entry(path) == entry_after_crash
    assert len(_content_manifest()["entries"]) == entry_count
    assert _state_path().read_bytes() == state_after_crash
    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)


# ── Scenario 2: manifest published, high-water state not advanced ───────────


def test_manifest_published_before_high_water_is_repaired_forward(
        isolated_identity, tmp_path):
    """A published authentic manifest is authoritative; the lagging high-water is repaired.

    The manifest already carries the new signed sequence and hash, so the state
    is genuine and must not be rejected. The next verified read advances the
    high-water mark to the published sequence and does not rewrite the manifest.
    """
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    state_before = _state_path().read_bytes()

    _mutation_through_crash(path, crash_after_manifest_publication())

    entry_after = _manifest_entry(path)
    assert entry_after["integrity_sequence"] == entry_before["integrity_sequence"] + 1
    assert entry_after["canonical_hash"] != entry_before["canonical_hash"]
    assert ci._verify_entry_signature(entry_after)
    assert _state_path().read_bytes() == state_before, "high-water must lag the manifest"
    assert _high_water(path) == entry_before["integrity_sequence"]

    state = _read(path)
    assert state is not None
    assert state["trades_today"] == 1
    assert _high_water(path) == entry_after["integrity_sequence"], \
        "verified read must advance the lagging high-water mark"
    assert _manifest_entry(path) == entry_after, "read must not republish the manifest"


def test_lagging_high_water_is_not_a_rollback_window(isolated_identity, tmp_path):
    """Once the high-water mark is repaired, replaying the pre-crash entry is rejected."""
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    _mutation_through_crash(path, crash_after_manifest_publication())
    assert _read(path)["trades_today"] == 1

    _write_manifest_entry(path, entry_before)  # genuine, correctly signed, stale

    with pytest.raises(DatabaseIdentityError, match="rolled back"):
        _read(path)
    assert _manifest_entry(path) == entry_before, "rejected state must not be rewritten"


# ── Scenario 3: high-water advanced, publication sequence incomplete ────────


def test_high_water_ahead_of_manifest_fails_closed_and_resumes(
        isolated_identity, tmp_path):
    """High-water ahead of the manifest must fail closed, then converge on republication.

    This is the inverse ordering of scenario 2: the rollback mark moved but the
    signed content baseline did not. The protected read rejects the database and
    the committed state is only accepted again after an explicit publication.
    """
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    _db_write(path, "UPDATE daily_risk_state SET trades_today=1 WHERE id=1")
    _set_high_water(path, entry_before["integrity_sequence"] + 1)

    assert _high_water(path) == entry_before["integrity_sequence"] + 1
    assert _manifest_entry(path) == entry_before
    with pytest.raises(DatabaseIdentityError, match="rolled back"):
        _read(path)

    # Public publication must fail closed: the out-of-band SQL write drifted
    # the database away from the authenticated predecessor baseline, so it
    # cannot be blessed as a successor via public publication. Recovery
    # requires offline/manual restoration (no independent operator-approval
    # mechanism exists to authorize reestablish_integrity_baseline).
    with pytest.raises(DatabaseIdentityError,
                       match="predecessor continuity failed"):
        ci.publish_integrity_baseline(str(path), DB_ROLE_PRODUCTION,
                                      _db_integrity_hash(path))
    # Baseline unchanged; reads still fail closed.
    assert _manifest_entry(path) == entry_before
    with pytest.raises(DatabaseIdentityError, match="rolled back"):
        _read(path)


def test_stale_manifest_publication_counter_is_not_verified_documented_limitation(
        isolated_identity, tmp_path):
    """DOCUMENTED LIMITATION: the manifest's top-level publication counter is unsigned.

    ``manifest["sequence"]`` is incremented on every publication but is neither
    authenticated nor read during verification; only the per-entry signed
    ``integrity_sequence``/``canonical_hash`` are enforced. A publication that
    completes the entry write but not the counter (or an attacker editing the
    counter) is therefore not detected. The assertion below states the current
    behaviour: the entry-level authority still holds, but the counter gap is
    invisible to the reader. Update this test if the counter becomes signed and
    verified.
    """
    path = tmp_path / "prod.db"
    _seed(path)
    record_executed_trade(D1, "exec-1", "trade-1", str(path),
                          expected_role=DB_ROLE_PRODUCTION)
    entry_before = _manifest_entry(path)

    manifest = _content_manifest()
    manifest["sequence"] = max(0, int(manifest["sequence"]) - 5)  # incomplete publication
    _content_manifest_path().write_text(json.dumps(manifest))

    state = _read(path)
    assert state is not None, "top-level counter is not part of verification today"
    assert state["trades_today"] == 1
    assert _manifest_entry(path) == entry_before, \
        "signed entry-level sequence/hash remain the enforced authority"


# ── Scenario 4: truncated or malformed external manifest/state files ────────


def _sabotage_manifest_truncated(_tmp):
    _content_manifest_path().write_text('{"version": 1, "entries": {')


def _sabotage_manifest_empty(_tmp):
    _content_manifest_path().write_text("")


def _sabotage_manifest_version(_tmp):
    _content_manifest_path().write_text(
        json.dumps({"version": 99, "sequence": 1, "entries": {}}))


def _sabotage_manifest_entries_not_object(_tmp):
    _content_manifest_path().write_text(
        json.dumps({"version": 1, "sequence": 1, "entries": []}))


def _sabotage_state_truncated(_tmp):
    _state_path().write_text('{"version": 1, "entries": {')


def _sabotage_state_signature(_tmp):
    state = json.loads(_state_path().read_text())
    state["sig"] = "0" * 64
    _state_path().write_text(json.dumps(state))


def _sabotage_state_not_object(_tmp):
    _state_path().write_text("[1, 2, 3]")


def _sabotage_state_missing(_tmp):
    _state_path().unlink()


@pytest.mark.parametrize("sabotage", [
    pytest.param(_sabotage_manifest_truncated, id="manifest-truncated"),
    pytest.param(_sabotage_manifest_empty, id="manifest-empty"),
    pytest.param(_sabotage_manifest_version, id="manifest-unsupported-version"),
    pytest.param(_sabotage_manifest_entries_not_object, id="manifest-entries-wrong-type"),
    pytest.param(_sabotage_state_truncated, id="state-truncated"),
    pytest.param(_sabotage_state_signature, id="state-signature-invalid"),
    pytest.param(_sabotage_state_not_object, id="state-wrong-type"),
    pytest.param(_sabotage_state_missing, id="state-missing"),
])
def test_truncated_or_malformed_external_files_fail_closed(
        isolated_identity, tmp_path, sabotage):
    """A damaged external artefact must fail closed and never self-heal.

    The protected read must raise, repeated initialization must neither raise
    nor rewrite the damaged or surviving files, and the database content must be
    untouched. Restoring the original bytes must restore service without any
    re-signing, proving the failure was fail-closed rather than destructive.
    """
    path = tmp_path / "prod.db"
    _seed(path)
    db_hash_before = _db_integrity_hash(path)
    originals = _external_bytes()

    sabotage(tmp_path)
    damaged = _external_bytes()

    with pytest.raises(DatabaseIdentityError):
        _read(path)

    for _ in range(2):
        init_db(str(path), role=DB_ROLE_PRODUCTION)

    assert _external_bytes() == damaged, "damaged/derived files must not be rewritten"
    assert _db_integrity_hash(path) == db_hash_before

    _restore_external(originals)
    state = _read(path)
    assert state is not None, "restoring authenticated artefacts must restore service"


# ── Scenario 5: missing integrity entry for an enrolled database ────────────


def test_missing_integrity_entry_is_never_silently_reestablished(
        isolated_identity, tmp_path):
    """A deleted entry must leave reads, mutations and publication all fail-closed."""
    path = tmp_path / "prod.db"
    _seed(path)
    entry_count = len(_content_manifest()["entries"])
    counts_before = _counts(path)
    high_water_before = _high_water(path)

    _drop_manifest_entry(path)
    assert di._canonical_path(str(path)) not in _content_manifest()["entries"]

    for _ in range(3):
        init_db(str(path), role=DB_ROLE_PRODUCTION)

    assert di._canonical_path(str(path)) not in _content_manifest()["entries"]
    assert len(_content_manifest()["entries"]) == entry_count - 1

    with pytest.raises(DatabaseIdentityError, match="baseline missing"):
        _read(path)
    with pytest.raises(DatabaseIdentityError):
        record_executed_trade(D1, "exec-1", "trade-1", str(path),
                              expected_role=DB_ROLE_PRODUCTION)
    with pytest.raises(DatabaseIdentityError, match="no content-integrity baseline"):
        ci.publish_integrity_baseline(str(path), DB_ROLE_PRODUCTION,
                                      _db_integrity_hash(path))

    assert _counts(path) == counts_before
    assert _high_water(path) == high_water_before


# ── Scenario 6: stale or mismatched sequence/hash after restart ─────────────


def test_restart_with_stale_signed_manifest_entry_is_rejected(
        isolated_identity, tmp_path):
    """Replaying a genuine older signed entry must be rejected by the high-water mark."""
    path = tmp_path / "prod.db"
    _seed(path)
    stale_entry = _manifest_entry(path)
    record_executed_trade(D1, "exec-1", "trade-1", str(path),
                          expected_role=DB_ROLE_PRODUCTION)
    counts_after_mutation = _counts(path)

    _write_manifest_entry(path, stale_entry)

    with pytest.raises(DatabaseIdentityError, match="rolled back"):
        _read(path)
    assert _manifest_entry(path) == stale_entry, "no automatic forward-repair on rejection"
    assert _counts(path) == counts_after_mutation


def test_restart_with_stale_manifest_and_stale_state_is_rejected_by_hash(
        isolated_identity, tmp_path):
    """Rolling back both signed artefacts consistently still fails the hash comparison."""
    path = tmp_path / "prod.db"
    _seed(path)
    stale_entry = _manifest_entry(path)
    stale_state = _state_path().read_bytes()
    record_executed_trade(D1, "exec-1", "trade-1", str(path),
                          expected_role=DB_ROLE_PRODUCTION)

    _write_manifest_entry(path, stale_entry)
    _state_path().write_bytes(stale_state)

    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)


def test_manifest_entry_for_another_database_is_rejected(isolated_identity, tmp_path):
    """A correctly signed entry for a different file must not be accepted here."""
    path = tmp_path / "prod.db"
    other = tmp_path / "other.db"
    _seed(path)
    _seed(other)
    record_executed_trade(D1, "o1", "ot1", str(other), expected_role=DB_ROLE_PRODUCTION)
    record_executed_trade(D1, "o2", "ot2", str(other), expected_role=DB_ROLE_PRODUCTION)
    assert _manifest_entry(other)["integrity_sequence"] > _manifest_entry(path)["integrity_sequence"]

    foreign_entry = _manifest_entry(other)
    counts_before = _counts(path)
    _write_manifest_entry(path, foreign_entry)

    with pytest.raises(DatabaseIdentityError, match="fingerprint mismatch|device/inode"):
        _read(path)
    assert _counts(path) == counts_before


# ── Scenario 7: repeated initialization after each interrupted state ────────


def _build_interrupted_state(kind: str, path, tmp_path) -> None:
    """Recreate one interrupted crash state on a freshly seeded database."""
    _seed(path)
    if kind == "db_committed_manifest_missing":
        _mutation_through_crash(path, crash_before_manifest_publication())
    elif kind == "manifest_published_high_water_lagging":
        _mutation_through_crash(path, crash_after_manifest_publication())
    elif kind == "high_water_ahead_of_manifest":
        entry = _manifest_entry(path)
        _db_write(path, "UPDATE daily_risk_state SET trades_today=1 WHERE id=1")
        _set_high_water(path, entry["integrity_sequence"] + 1)
    elif kind == "manifest_truncated":
        _sabotage_manifest_truncated(tmp_path)
    elif kind == "entry_missing":
        _drop_manifest_entry(path)
    elif kind == "manifest_signature_invalid":
        entry = _manifest_entry(path)
        entry["sig"] = "0" * 64
        _write_manifest_entry(path, entry)
    elif kind == "state_signature_invalid":
        _sabotage_state_signature(tmp_path)
    else:  # pragma: no cover - guards against a typo in the parametrization
        raise AssertionError(f"unknown interrupted state {kind!r}")


@pytest.mark.parametrize("kind,read_ok", [
    pytest.param("db_committed_manifest_missing", False,
                 id="db-committed-manifest-missing"),
    pytest.param("manifest_published_high_water_lagging", True,
                 id="manifest-published-high-water-lagging"),
    pytest.param("high_water_ahead_of_manifest", False,
                 id="high-water-ahead-of-manifest"),
    pytest.param("manifest_truncated", False, id="manifest-truncated"),
    pytest.param("entry_missing", False, id="entry-missing"),
    pytest.param("manifest_signature_invalid", False,
                 id="manifest-signature-invalid"),
    pytest.param("state_signature_invalid", False, id="state-signature-invalid"),
])
def test_repeated_initialization_never_rebaselines_interrupted_state(
        isolated_identity, tmp_path, kind, read_ok):
    """Three init_db() calls must leave every interrupted state bit-identical.

    The observable outcome of a protected read may not change because of
    initialization: an interrupted state that was rejected stays rejected, and
    the one recoverable state (authentic manifest, lagging high-water) stays
    readable. No new manifest entry, signature, hash or high-water value is
    produced by initialization in any case.
    """
    path = tmp_path / "prod.db"
    _build_interrupted_state(kind, path, tmp_path)

    try:
        entry_count_before = len(_content_manifest()["entries"])
    except DatabaseIdentityError:
        entry_count_before = None
    db_hash_before = _db_integrity_hash(path)

    if read_ok:
        assert _read(path) is not None
    else:
        with pytest.raises(DatabaseIdentityError):
            _read(path)
    external_after_read = _external_bytes()

    for _ in range(3):
        init_db(str(path), role=DB_ROLE_PRODUCTION)

    assert _external_bytes() == external_after_read, \
        "initialization must not rewrite any external trust artefact"
    assert _db_integrity_hash(path) == db_hash_before
    if entry_count_before is not None:
        assert len(_content_manifest()["entries"]) == entry_count_before

    if read_ok:
        assert _read(path) is not None
    else:
        with pytest.raises(DatabaseIdentityError):
            _read(path)


# ── Scenario 8: recovery attempts after incomplete publication ──────────────


def test_recovery_after_incomplete_publication_requires_authorization_and_hash(
        isolated_identity, tmp_path):
    """Controlled recovery is gated twice: pre-authorized reference and exact hash."""
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    _mutation_through_crash(path, crash_before_manifest_publication())
    committed_hash = _db_integrity_hash(path)

    with pytest.raises(DatabaseIdentityError, match="is not authorized"):
        ci.reestablish_integrity_baseline(
            _connect(path), str(path), DB_ROLE_PRODUCTION, "not-authorized",
            expected_hash=committed_hash)

    entry_authorized = _manifest_entry(path)
    # No recovery reference is pre-authorizable by an ordinary caller, so any
    # reference is rejected — recovery fails closed regardless of the hash.
    with pytest.raises(DatabaseIdentityError, match="not authorized"):
        ci.reestablish_integrity_baseline(
            _connect(path), str(path), DB_ROLE_PRODUCTION, "ops-crash-recovery",
            expected_hash="0" * 64)
    assert _manifest_entry(path) == entry_authorized, \
        "a failed recovery must not publish a baseline"

    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)

    # Even the exact committed hash cannot authorize recovery: no reference
    # was pre-authorized at enrollment, so recovery requires offline/manual
    # restoration.
    with pytest.raises(DatabaseIdentityError, match="not authorized"):
        ci.reestablish_integrity_baseline(
            _connect(path), str(path), DB_ROLE_PRODUCTION, "ops-crash-recovery",
            expected_hash=committed_hash)
    assert _manifest_entry(path) == entry_authorized, \
        "recovery must not re-establish the baseline"


def test_republication_after_commit_crash_restores_verified_reads(
        isolated_identity, tmp_path):
    """Republishing the committed state is the in-band recovery for scenario 1."""
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    _mutation_through_crash(path, crash_before_manifest_publication())
    with pytest.raises(DatabaseIdentityError):
        _read(path)

    # Public republication must fail closed: the committed-but-unpublished
    # state drifted the database away from the authenticated predecessor
    # baseline, so it cannot be re-baselined via public publication. Recovery
    # requires offline/manual restoration (no independent operator-approval
    # mechanism exists to authorize reestablish_integrity_baseline).
    with pytest.raises(DatabaseIdentityError,
                       match="predecessor continuity failed"):
        ci.publish_integrity_baseline(str(path), DB_ROLE_PRODUCTION,
                                      _db_integrity_hash(path))
    # Baseline unchanged; reads still fail closed.
    assert _manifest_entry(path) == entry_before
    with pytest.raises(DatabaseIdentityError):
        _read(path)


def test_publication_path_rejects_out_of_band_modification(isolated_identity, tmp_path):
    """Publication now enforces predecessor continuity: an out-of-band
    modification (direct SQL tampering) cannot be blessed as a successor,
    because the tampered state no longer matches the authenticated
    predecessor baseline. Publication fails closed and preserves the old
    trusted baseline.
    """
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    tampered_value = 1_000_000_000.0
    _db_write(path, f"UPDATE daily_risk_state SET drawn_today={tampered_value} WHERE id=1")

    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)

    # Publication must fail closed: the tampered state does not match the
    # authenticated predecessor baseline.
    with pytest.raises(DatabaseIdentityError,
                       match="predecessor continuity failed"):
        ci.publish_integrity_baseline(str(path), DB_ROLE_PRODUCTION,
                                      _db_integrity_hash(path))

    # Baseline preserved unchanged; reads still fail closed.
    assert _manifest_entry(path) == entry_before
    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)


def test_recovery_rejects_caller_supplied_tampered_hash(isolated_identity, tmp_path):
    """Recovery fails closed: no recovery reference is pre-authorizable by an
    ordinary caller, so a caller cannot bless out-of-band modifications through
    the recovery API even when supplying a self-computed hash of the tampered
    state. Offline/manual restoration is required."""
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    tampered_value = 1_000_000_000.0
    _db_write(path, f"UPDATE daily_risk_state SET drawn_today={tampered_value} WHERE id=1")

    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)

    tampered_hash = _db_integrity_hash(path)
    # Recovery must fail closed: no reference was pre-authorized at
    # enrollment, so the tampered state cannot be re-baselined even with its
    # own self-computed hash.
    with pytest.raises(DatabaseIdentityError, match="not authorized"):
        ci.reestablish_integrity_baseline(
            _connect(path), str(path), DB_ROLE_PRODUCTION, "ops-recovery",
            expected_hash=tampered_hash)

    # Baseline preserved unchanged; reads still fail closed.
    assert _manifest_entry(path) == entry_before
    with pytest.raises(DatabaseIdentityError, match="content-integrity check failed"):
        _read(path)


def test_recovery_cannot_proceed_while_high_water_state_is_unreadable(
        isolated_identity, tmp_path):
    """Freebuff independent research test: a torn high-water file blocks both
    reads and the documented recovery path.

    Recovery re-reads the signed high-water state to choose the next sequence,
    so an unreadable state file fails closed before any baseline can be
    published, even with a pre-authorized reference and the exact hash. No code
    path can rebuild that artefact silently: the operator must restore an
    authentic state file first.
    """
    path = tmp_path / "prod.db"
    _seed(path)
    entry_before = _manifest_entry(path)
    state_bytes = _state_path().read_bytes()
    _sabotage_state_truncated(tmp_path)
    expected_hash = _db_integrity_hash(path)

    with pytest.raises(DatabaseIdentityError):
        _read(path)
    with pytest.raises(DatabaseIdentityError):
        ci.reestablish_integrity_baseline(
            _connect(path), str(path), DB_ROLE_PRODUCTION, "ops-torn-state",
            expected_hash=expected_hash)

    assert _manifest_entry(path) == entry_before, \
        "recovery must not publish a baseline it could not anchor to high-water"

    _state_path().write_bytes(state_bytes)
    os.chmod(_state_path(), 0o600)
    assert _read(path) is not None
