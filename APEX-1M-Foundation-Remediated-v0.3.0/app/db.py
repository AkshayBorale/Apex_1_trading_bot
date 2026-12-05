"""
APEX-1M SQLite WAL Schema
Phase 1 foundation: atomic intent creation, restart reconciliation, persistent risk state.
All tables use WAL mode for concurrent read safety. BEGIN IMMEDIATE for write serialization.
"""

import sqlite3
import os
import json
import math
import numbers
from .config import (sign_payload, verify_hmac, _canonical_payload,
                     MAX_FORWARD_DATE_SKIP_DAYS, MAX_DAY_START_EQUITY_DEVIATION_RATIO)
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any, ContextManager, Iterable
from dataclasses import dataclass


def _finite_number(value: Any) -> bool:
    if value is None or isinstance(value, bool) or not isinstance(value, numbers.Real):
        return False
    try:
        return math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


@dataclass(frozen=True)
class BrokerDateAuthority:
    """Typed authority for a broker trading-date transition.

    trust_origin identifies where the authority comes from:
    - "test_only_synthetic": explicit SHADOW_SIM research-only synthetic authority.
      Never accepted as proof of broker origin; production paths never supply it.
    - "broker_timestamp": authenticated broker timestamp (B-17). Not yet available;
      any supplied broker_timestamp authority fails closed until B-17 is resolved.
    """
    trust_origin: str
    broker_id: str
    server_id: str
    account_id: str
    reference: str


TEST_ONLY_SYNTHETIC_DATE_AUTHORITY = BrokerDateAuthority(
    trust_origin="test_only_synthetic",
    broker_id="TEST",
    server_id="TEST",
    account_id="TEST",
    reference="synthetic-test-authority",
)


def _require_date_authority(authority: BrokerDateAuthority, *, allow_synthetic: bool = False) -> None:
    """Require a recognized date authority before any trading-date transition.

    Fails closed: no authority, or any origin other than the explicitly
    test-only synthetic authority (when allow_synthetic=True), is rejected.
    B-17 (production broker-date authenticity) remains unresolved, so
    broker_timestamp authority cannot be verified and is not accepted.

    On the production path (allow_synthetic=False), NO authority origin is
    recognized — synthetic authority included — so production date
    advancement remains unavailable until B-17 is resolved.
    """
    if authority is None:
        raise ValueError(
            "no trusted broker-date authority for date transition; "
            "B-17 broker-date authenticity is unresolved"
        )
    if not isinstance(authority, BrokerDateAuthority):
        raise ValueError(
            "date authority must be a BrokerDateAuthority; caller-controlled "
            "strings and references are not accepted as proof of broker origin"
        )
    if allow_synthetic:
        if authority.trust_origin != "test_only_synthetic":
            raise ValueError(
                f"untrusted simulation date authority origin "
                f"{authority.trust_origin!r}; only test_only_synthetic is "
                f"accepted for SHADOW_SIM simulation"
            )
    else:
        # Production path: no origin is recognized until B-17 is resolved.
        # Synthetic authority is explicitly rejected regardless of field
        # values, broker identity, reference string, or construction method.
        raise ValueError(
            f"untrusted broker-date authority origin "
            f"{authority.trust_origin!r}; B-17 broker-date authenticity is "
            f"unresolved; production date advancement is unavailable"
        )


# ── Database Role / Persistent Identity (B-18 R4 + R5) ────────────────────
# R4 kept the role inside the database (table `database_identity`); R5 makes
# the externally signed manifest (app.database_identity) the authoritative
# identity source. The in-database table is retained as a cross-check: a
# database can no longer establish its own trusted identity merely by
# claiming a role in a table.
from .database_identity import (  # noqa: E402
    DATABASE_IDENTITY_SQL,
    DB_ROLE_PRODUCTION,
    DB_ROLE_SHADOW_SIM,
    CLASSIFIED_DB_ROLES,
    DatabaseIdentityError,
    enroll_database,
    validate_database_identity,
    _bound_file,
    _canonical_path,
    _file_identity,
    _find_entry,
    _read_manifest,
)
from .content_integrity import (  # noqa: E402
    verify_integrity_baseline,
    publish_integrity_baseline,
    _advance_integrity_baseline,
    compute_integrity_hash,
    reestablish_integrity_baseline,
    INTEGRITY_SCOPE,
)

# ── DB Path & WAL Setup ────────────────────────────────────────────────────
# Database located at: ~/apex-1m/state/apex-1m.db
# WAL mode enabled for concurrent read safety alongside existing Wine MT5

def _get_db_path() -> str:
    """Return absolute path to SQLite database."""
    db_dir = Path.home() / "apex-1m" / "state"
    db_dir.mkdir(parents=True, exist_ok=True)
    return str(db_dir / "apex-1m.db")


# ── Database Context Manager ────────────────────────────────────────────────
class ApexDB(ContextManager):
    """SQLite WAL mode database context manager for APEX-1M."""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or _get_db_path()
        self._conn: Optional[sqlite3.Connection] = None

    def __enter__(self) -> sqlite3.Connection:
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")  # Stronger WAL durability for risk-state persistence
        self._conn.execute("PRAGMA foreign_keys=ON")  # Enforce declared relational constraints
        self._conn.execute("PRAGMA cache_size=-4096")  # 4MB cache to keep daemon footprint bounded
        self._conn.row_factory = sqlite3.Row
        return self._conn

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._conn:
            if exc_type:
                self._conn.rollback()
            else:
                self._conn.commit()
            self._conn.close()
            self._conn = None


# ── Schema Definition ───────────────────────────────────────────────────────
SCHEMA_SQL = """
-- daily_risk_state: Persistent daily drawdown state across daemon restarts
CREATE TABLE IF NOT EXISTS daily_risk_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    trade_date TEXT NOT NULL,              -- Broker calendar date (YYYY-MM-DD)
    equity_at_day_start REAL NOT NULL,     -- Account equity at day start
    drawn_today REAL NOT NULL DEFAULT 0.0, -- APEX-isolated net PnL drawn today (realized + floating + commission + swap)
    total_dd_today REAL NOT NULL DEFAULT 0.0,   -- Total account equity drawdown today
    max_equity_today REAL NOT NULL DEFAULT 0.0, -- Peak equity reached today
    min_equity_today REAL NOT NULL DEFAULT 0.0, -- Minimum equity reached today
    last_update_ts REAL NOT NULL,          -- Last update timestamp
    loss_streak INTEGER NOT NULL DEFAULT 0, -- Consecutive losses
    max_loss_streak INTEGER NOT NULL DEFAULT 0, -- Max loss streak today
    trades_today INTEGER NOT NULL DEFAULT 0, -- Trades executed today
    account_day_start_equity REAL NOT NULL DEFAULT 0.0,
    apex_day_start_equity REAL NOT NULL DEFAULT 0.0,
    apex_realized_net_pnl REAL NOT NULL DEFAULT 0.0,
    apex_floating_pnl REAL NOT NULL DEFAULT 0.0,
    cooldown_until_broker_ts REAL NOT NULL DEFAULT 0.0,
    locked INTEGER NOT NULL DEFAULT 0,
    lock_reason TEXT NOT NULL DEFAULT ''
);

-- order_intents: Deterministic intent records for idempotency (client_intent_id)
CREATE TABLE IF NOT EXISTS order_intents (
    intent_id TEXT PRIMARY KEY,
    asset TEXT NOT NULL,
    direction TEXT NOT NULL,
    volume REAL NOT NULL,
    sl REAL NOT NULL,
    tp REAL NOT NULL,
    entry_price REAL NOT NULL,
    intent_data TEXT NOT NULL,           -- JSON: full trade proposal
    status TEXT NOT NULL DEFAULT 'pending', -- pending, executed, rejected, expired
    created_ts REAL NOT NULL,              -- Intent creation timestamp
    executed_ts REAL,                      -- When intent was executed
    error_message TEXT,                    -- Rejection reason if any
    UNIQUE (asset, direction, sl, tp, volume, intent_data)
);

-- trades: Closed and open trade trade log (APEX-isolated)
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intent_id TEXT NOT NULL,               -- FK to order_intents for idempotency
    asset TEXT NOT NULL,
    magic INTEGER NOT NULL DEFAULT 2002,   -- APEX magic number
    direction TEXT NOT NULL,
    volume REAL NOT NULL,
    sl REAL NOT NULL,
    tp REAL NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL,                       -- NULL if still open
    pnl REAL,                              -- Realized PnL (NULL if open)
    pnl_commission REAL NOT NULL DEFAULT 0.0,
    pnl_swap REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'open',   -- open, closed, rejected, expired
    bar_ts INTEGER NOT NULL,               -- Bar timestamp when entry signaled
    entry_ts REAL NOT NULL,                -- Entry order timestamp
    exit_ts REAL,                          -- Exit timestamp (NULL if open)
    exit_reason TEXT,                      -- "TP", "SL", "COOLDOWN", etc.
    created_ts REAL NOT NULL,
    closed_ts REAL,
    intent_hash TEXT NOT NULL,             -- HMAC-SHA256 hash of intent for audit
    FOREIGN KEY (intent_id) REFERENCES order_intents(intent_id)
);

-- trade_features: Feature vectors for ML regime/session policy (batch job only)
CREATE TABLE IF NOT EXISTS trade_features (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intent_id TEXT NOT NULL,               -- FK to order_intents
    asset TEXT NOT NULL,
    bar_ts INTEGER NOT NULL,
    features_json TEXT NOT NULL,           -- JSON dict of feature vector
    generated_ts REAL NOT NULL,
    used_in_ml INTEGER NOT NULL DEFAULT 0, -- 0=not used, 1=used in batch ML job
    UNIQUE (intent_id, bar_ts)
);

-- broker_audit_log: Immutable audit log for all broker interactions
CREATE TABLE IF NOT EXISTS broker_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intent_id TEXT,                        -- Link to intent if applicable
    event_type TEXT NOT NULL,              -- "ORDER_PLACED", "ORDER_REJECTED", "ORDER_EXECUTED", etc.
    asset TEXT,
    ticket INTEGER,
    result TEXT NOT NULL,                  -- "SUCCESS", "REJECTED", "ERROR", "COOLDOWN"
    detail TEXT,                           -- Free-form detail
    spread_at_event REAL,
    sl_distance REAL,
    tick_broker_ts REAL,
    event_ts REAL NOT NULL,                -- Event timestamp
    hmac_sha256 TEXT NOT NULL,             -- HMAC-SHA256 of event for immutability
    created_ts REAL NOT NULL
);

-- processed_deals: Exactly-once closed trade processing by broker deal ID
CREATE TABLE IF NOT EXISTS processed_deals (
    deal_id TEXT PRIMARY KEY,
    broker_trade_date TEXT NOT NULL,
    processed_ts REAL NOT NULL,
    net_pnl REAL NOT NULL,
    ticket INTEGER NOT NULL DEFAULT 0,
    asset TEXT NOT NULL DEFAULT '',
    trade_id TEXT NOT NULL DEFAULT '',
    is_trade_complete INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS executed_trades (
    execution_id TEXT PRIMARY KEY,
    trade_id TEXT NOT NULL,
    broker_trade_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS logical_trade_outcomes (
    trade_id TEXT PRIMARY KEY,
    broker_trade_date TEXT NOT NULL,
    accumulated_net_pnl REAL NOT NULL DEFAULT 0,
    completed INTEGER NOT NULL DEFAULT 0
);
"""


# ── Schema Initialization ───────────────────────────────────────────────────
SCHEMA_VERSION = 9


def _run_migrations(conn: sqlite3.Connection) -> None:
    """Run ordered schema migrations atomically, preserving existing user data."""
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version > SCHEMA_VERSION:
        raise RuntimeError("database schema is newer than this application")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if version < 1:
            for statement in SCHEMA_SQL.split(";"):
                if statement.strip():
                    conn.execute(statement)
            version = 1
            conn.execute("PRAGMA user_version=1")
        if version < 2:
            _ensure_daily_columns(conn)
            _ensure_processed_deal_columns(conn)
            version = 2
            conn.execute("PRAGMA user_version=2")
        if version < 3:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(processed_deals)")}
            for name in ("gross_pnl", "commission_pnl", "swap_pnl", "fees_pnl", "slippage_pnl"):
                if name not in columns:
                    # Transitional v3 column; v4 discards this unverified attribution.
                    conn.execute("ALTER TABLE processed_deals ADD COLUMN %s REAL NOT NULL DEFAULT 0.0" % name)
                    if name == "gross_pnl":
                        conn.execute("UPDATE processed_deals SET gross_pnl=net_pnl")
            version = 3
            conn.execute("PRAGMA user_version=3")
        if version < 4:
            # v3 mislabeled canonical net as gross for legacy and new rows. Rebuild
            # with nullable components: NULL means unavailable, never fabricated zero.
            conn.execute("ALTER TABLE processed_deals RENAME TO processed_deals_v3")
            conn.execute("""CREATE TABLE processed_deals (
                deal_id TEXT PRIMARY KEY, broker_trade_date TEXT NOT NULL, processed_ts REAL NOT NULL,
                net_pnl REAL NOT NULL, ticket INTEGER NOT NULL DEFAULT 0, asset TEXT NOT NULL DEFAULT '',
                trade_id TEXT NOT NULL DEFAULT '', is_trade_complete INTEGER NOT NULL DEFAULT 0,
                gross_pnl REAL, commission_pnl REAL, swap_pnl REAL, fees_pnl REAL, slippage_pnl REAL)""")
            conn.execute("""INSERT INTO processed_deals
                (deal_id,broker_trade_date,processed_ts,net_pnl,ticket,asset,trade_id,is_trade_complete)
                SELECT deal_id,broker_trade_date,processed_ts,net_pnl,ticket,asset,trade_id,is_trade_complete
                FROM processed_deals_v3""")
            conn.execute("DROP TABLE processed_deals_v3")
            version = 4
            conn.execute("PRAGMA user_version=4")
        if version < 5:
            conn.execute("""CREATE TABLE position_reservations (
                slot INTEGER PRIMARY KEY CHECK(slot=1), intent_id TEXT NOT NULL UNIQUE,
                asset TEXT NOT NULL, direction TEXT NOT NULL, request_fingerprint TEXT NOT NULL,
                broker_trade_date TEXT NOT NULL,
                created_broker_ts REAL NOT NULL, expires_broker_ts REAL NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('reserved','submitted','open')),
                CHECK(expires_broker_ts > created_broker_ts))""")
            version = 5
            conn.execute("PRAGMA user_version=5")
        if version < 6:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(broker_audit_log)")}
            if "audit_prev_hash" not in columns:
                conn.execute("ALTER TABLE broker_audit_log ADD COLUMN audit_prev_hash TEXT NOT NULL DEFAULT ''")
            if "signature_version" not in columns:
                conn.execute("ALTER TABLE broker_audit_log ADD COLUMN signature_version INTEGER NOT NULL DEFAULT 1")
            conn.execute("CREATE TRIGGER IF NOT EXISTS broker_audit_no_update BEFORE UPDATE ON broker_audit_log BEGIN SELECT RAISE(ABORT,'audit log is append-only'); END")
            conn.execute("CREATE TRIGGER IF NOT EXISTS broker_audit_no_delete BEFORE DELETE ON broker_audit_log BEGIN SELECT RAISE(ABORT,'audit log is append-only'); END")
            version = 6
            conn.execute("PRAGMA user_version=6")
        if version < 7:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(processed_deals)")}
            if "currency" not in columns:
                conn.execute("ALTER TABLE processed_deals ADD COLUMN currency TEXT")
            if "pnl_unit" not in columns:
                conn.execute("ALTER TABLE processed_deals ADD COLUMN pnl_unit TEXT")
            version = 7
            conn.execute("PRAGMA user_version=7")
        if version < 8:
            # v8: lossless rollover archive, logical-trade entry provenance and
            # partial-close reconciliation timestamps. Older rows keep NULL entry date.
            conn.execute("""CREATE TABLE IF NOT EXISTS daily_risk_state_history (
                trade_date TEXT PRIMARY KEY,
                archived_ts REAL NOT NULL,
                state_json TEXT NOT NULL,
                rollover_to TEXT NOT NULL DEFAULT '',
                rollover_authorization TEXT NOT NULL DEFAULT '')""")
            outcome_columns = {row[1] for row in conn.execute("PRAGMA table_info(logical_trade_outcomes)")}
            for name, declaration in (
                ("opened_broker_trade_date", "TEXT"),
                ("opened_broker_ts", "REAL NOT NULL DEFAULT 0.0"),
                ("last_deal_broker_ts", "REAL NOT NULL DEFAULT 0.0"),
            ):
                if name not in outcome_columns:
                    conn.execute(f"ALTER TABLE logical_trade_outcomes ADD COLUMN {name} {declaration}")
            conn.execute("""UPDATE logical_trade_outcomes
                SET opened_broker_trade_date=(SELECT e.broker_trade_date FROM executed_trades e
                    WHERE e.trade_id=logical_trade_outcomes.trade_id ORDER BY e.broker_trade_date LIMIT 1)
                WHERE opened_broker_trade_date IS NULL""")
            version = 8
            conn.execute("PRAGMA user_version=8")
        if version < 9:
            # v9: replay-protection ledger for reconciliation evidence. A reference
            # consumed for one intent cannot be reused to release another.
            conn.execute("""CREATE TABLE IF NOT EXISTS reservation_reconciliation_evidence (
                reference TEXT PRIMARY KEY,
                intent_id TEXT NOT NULL,
                consumed_ts REAL NOT NULL
            )""")
            version = 9
            conn.execute("PRAGMA user_version=9")
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM daily_risk_state WHERE id=1")
        if cursor.fetchone()[0] == 0:
            cursor.execute("""INSERT INTO daily_risk_state
                (id,trade_date,equity_at_day_start,drawn_today,total_dd_today,max_equity_today,
                 min_equity_today,last_update_ts,loss_streak,max_loss_streak,trades_today)
                VALUES(1,'UNINITIALIZED',0,0,0,0,0,0,0,0,0)""")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def init_db(db_path: str = None, conn: sqlite3.Connection = None, role: str = None) -> None:
    """Initialize the database with all required tables.

    Accepts either a db_path string or an existing sqlite3.Connection (as db_path or conn).

    When `role` is provided, the database is persistently classified with that
    role. An unclassified, missing, malformed or conflicting role fails closed:
    an existing database is never silently relabeled and a conflicting role is
    rejected. When `role` is None, no classification is performed and the
    database keeps whatever role it already has (unclassified databases fail
    closed at every state-mutating boundary).

    Recovery-reference provisioning is intentionally NOT supported here:
    recovery references cannot be provisioned by an ordinary init_db caller,
    and there is no independent operator-approval mechanism. With no
    pre-authorized recovery reference, controlled recovery fails closed and
    requires offline/manual restoration.
    """
    # Handle case where a Connection is passed as db_path (first positional arg)
    if isinstance(db_path, sqlite3.Connection):
        conn = db_path
        db_path = None

    if role is not None and role not in CLASSIFIED_DB_ROLES:
        raise ValueError(
            f"unknown database role {role!r}; expected one of "
            f"{sorted(CLASSIFIED_DB_ROLES)}"
        )

    if conn is None:
        with ApexDB(db_path) as new_conn:
            _run_migrations(new_conn)
            if role is not None:
                # enroll_database establishes the signed identity entry and, on
                # first-time enrollment, atomically creates the initial
                # integrity baseline. Re-enrollment is idempotent and never
                # touches an existing baseline.
                enroll_database(new_conn, db_path, role)
    else:
        _run_migrations(conn)
        if role is not None:
            effective_path = db_path if db_path is not None else _bound_file(conn)
            enroll_database(conn, effective_path, role)


def _database_role_row(conn: sqlite3.Connection):
    """Return the persistent role row, or None if the database is unclassified.

    A missing table, missing row, or unreadable identity means unclassified.
    """
    try:
        return conn.execute("SELECT role FROM database_identity WHERE id = 1").fetchone()
    except sqlite3.OperationalError:
        return None


def _validate_database_role(conn: sqlite3.Connection, *, expected_role: str = None,
                            require_classified: bool = True) -> str:
    """Validate a database's persistent role; fail closed on any ambiguity.

    If `expected_role` is given, the database must carry exactly that role.
    Otherwise the database must carry any recognized classified role.
    """
    row = _database_role_row(conn)
    if row is None:
        raise ValueError(
            "database is unclassified; initialize it with an explicit role via "
            "init_db(..., role='PRODUCTION'|'SHADOW_SIM') before state mutation"
        )
    role = row[0]
    if role not in CLASSIFIED_DB_ROLES:
        raise ValueError(f"database role is malformed: {role!r}")
    if expected_role is not None and role != expected_role:
        raise ValueError(
            f"database role mismatch: expected {expected_role}, database is {role}"
        )
    return role


# ── Restart Reconciliation Queries ──────────────────────────────────────────
def reconcile_on_restart(db_path: str = None, conn: sqlite3.Connection = None, broker_trade_date: str = None,
                         broker_ts: float = None,
                         broker_confirmed_absent_intents: Optional[Iterable[str]] = None,
                         reconciliation_reference: str = None,
                         *,
                         expected_role: str) -> Dict[str, Any]:
    """
    Restart reconciliation: reconstruct state from DB on daemon restart.
    Returns reconstructed risk state and pending intents.

    Accepts either a db_path string or an existing sqlite3.Connection (as db_path or conn).
    A dispatched (submitted/open) claim is never expired by time. It can only be released
    when the caller supplies the intents an authenticated broker snapshot proves absent,
    together with a reconciliation_reference that is recorded in the audit log.
    """
    if broker_trade_date is not None:
        broker_trade_date = _validate_broker_date(broker_trade_date)
    # Handle case where a Connection is passed as db_path (first positional arg)
    if isinstance(db_path, sqlite3.Connection):
        conn = db_path
        db_path = None

    close_after = False
    if conn is not None:
        # Use existing connection
        cursor = conn.cursor()
    else:
        # Same hardened connection contract as every other state reader: WAL,
        # synchronous=FULL, foreign keys enforced and a bounded cache.
        conn = get_connection(db_path)
        cursor = conn.cursor()
        close_after = True

    # Validate identity before any protected read, reservation release, or
    # state reconstruction (R6-02 Finding #5). Bound to the live connection's
    # backing file so an existing connection cannot bypass the boundary.
    effective_path = db_path if db_path is not None else _bound_file(conn)
    role = verify_integrity_baseline(conn, effective_path, expected_role=expected_role)

    released_reservations: List[str] = []
    try:
        _require_current_schema(conn)
        if broker_ts is not None:
            if not _finite_number(broker_ts) or broker_ts <= 0:
                raise ValueError("broker_ts must be finite positive broker epoch seconds")
            owns_cleanup_transaction = not conn.in_transaction
            if owns_cleanup_transaction:
                conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM position_reservations WHERE state='reserved' AND expires_broker_ts<=?",
                         (float(broker_ts),))
            if owns_cleanup_transaction:
                conn.execute("COMMIT")
            # Publish externally after commit (separate persistence resource).
            _advance_integrity_baseline(effective_path, role, compute_integrity_hash(conn))
        if broker_confirmed_absent_intents is not None:
            if (not isinstance(reconciliation_reference, str) or not reconciliation_reference.strip()
                    or len(reconciliation_reference) > 200):
                raise ValueError("reconciliation_reference is required to release a dispatched claim")
            absent_ids = list(broker_confirmed_absent_intents)
            for intent_id in absent_ids:
                if not isinstance(intent_id, str) or not intent_id.strip():
                    raise ValueError("broker_confirmed_absent_intents must contain non-empty intent ids")
            # Production fails closed: caller-supplied absent-intent lists are
            # never trusted as broker evidence (G1 BLOCKED).
            if role == DB_ROLE_PRODUCTION or expected_role == DB_ROLE_PRODUCTION:
                released_reservations = []
            else:
                owns_release_transaction = not conn.in_transaction
                if owns_release_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                for intent_id in absent_ids:
                    claim = conn.execute("SELECT * FROM position_reservations WHERE intent_id=?",
                                         (intent_id,)).fetchone()
                    if claim is None or claim["state"] == "reserved":
                        continue
                    # Replay protection for reused references across intents.
                    prior = conn.execute(
                        "SELECT intent_id FROM reservation_reconciliation_evidence WHERE reference=?",
                        (reconciliation_reference.strip(),)).fetchone()
                    if prior is not None and prior["intent_id"] != intent_id:
                        raise ValueError("reconciliation_reference replayed for a different intent")
                    log_audit_event(conn, "RESERVATION_RECONCILED", claim["asset"], None, "SUCCESS",
                                    detail="broker-confirmed absent (%s): %s" % (claim["state"],
                                                                                 reconciliation_reference.strip()),
                                    intent_id=intent_id,
                                    expected_role=expected_role)
                    conn.execute("DELETE FROM position_reservations WHERE intent_id=?", (intent_id,))
                    conn.execute("""INSERT OR REPLACE INTO reservation_reconciliation_evidence
                                    (reference, intent_id, consumed_ts) VALUES (?,?,?)""",
                                (reconciliation_reference.strip(), intent_id,
                                 float(broker_ts) if broker_ts is not None else 0.0))
                    released_reservations.append(intent_id)
                if owns_release_transaction:
                    conn.execute("COMMIT")
                # Publish externally after commit (separate persistence resource).
                _advance_integrity_baseline(effective_path, role, compute_integrity_hash(conn))
        # Broker trade date is the only valid day key; caller must supply it.
        # Restart recovery never compares against local or UTC wall-clock dates.
        cursor.execute(
            "SELECT * FROM daily_risk_state WHERE id = 1"
        )
        row = cursor.fetchone()
        if row:
            state = _row_to_dict(cursor, row)
        else:
            # Re-initialize
            init_db(db_path=db_path, conn=conn)
            state = {
                "trade_date": None,
                "equity_at_day_start": 0.0,
                "drawn_today": 0.0,
                "total_dd_today": 0.0,
                "max_equity_today": 0.0,
                "min_equity_today": 0.0,
                "last_update_ts": 0.0,
                "loss_streak": 0,
                "max_loss_streak": 0,
                "trades_today": 0,
            }

        # Get pending/active orders (not yet executed)
        cursor.execute(
            "SELECT * FROM order_intents WHERE status IN ('pending', 'active')"
        )
        pending_intents = [_row_to_dict(cursor, r) for r in cursor.fetchall()]

        # Get open trades
        cursor.execute(
            "SELECT * FROM trades WHERE status = 'open'"
        )
        open_trades = [_row_to_dict(cursor, r) for r in cursor.fetchall()]
        cursor.execute("SELECT * FROM position_reservations WHERE slot=1")
        position_reservation = cursor.fetchone()

        # Get today's loss streak
        cursor.execute(
            "SELECT loss_streak, max_loss_streak FROM daily_risk_state WHERE id = 1"
        )
        streak_row = cursor.fetchone()
        loss_streak = streak_row["loss_streak"] if streak_row else 0
        max_loss_streak = streak_row["max_loss_streak"] if streak_row else 0

        # Get today's trade count
        cursor.execute(
            "SELECT trades_today FROM daily_risk_state WHERE id = 1"
        )
        trade_row = cursor.fetchone()
        trades_today = trade_row["trades_today"] if trade_row else 0

        return {
            "daily_risk_state": state,
            "pending_intents": pending_intents,
            "open_trades": open_trades,
            "position_reservation": _row_to_dict(cursor, position_reservation) if position_reservation else None,
            "reservation_requires_broker_reconciliation": bool(
                position_reservation and position_reservation["state"] in {"submitted", "open"}),
            "released_reservations": list(released_reservations),
            "unresolved_logical_trades": get_unresolved_logical_trades(conn, expected_role=expected_role),
            "loss_streak": loss_streak,
            "max_loss_streak": max_loss_streak,
            "trades_today": trades_today,
            "needs_daily_reset": (broker_trade_date is None or state.get("trade_date") != broker_trade_date),
        }
    finally:
        if close_after and conn:
            conn.close()


# ── Idempotency: Deterministic Intent ID ────────────────────────────────────
def make_intent_id(asset: str, playbook: str, bar_ts: int, direction: str) -> str:
    """
    Generate deterministic client_intent_id.
    Format: APEX1M_<ASSET>_<PLAYBOOK>_<BAR_TS>_<DIR>

    Example: APEX1M_XAUUSD_M1_BREAKOUT_50000_BUY
    """
    if isinstance(bar_ts, bool) or not isinstance(bar_ts, int):
        raise ValueError("bar_ts must be an integer broker timestamp, not bool")
    return f"APEX1M_{asset.upper()}_{playbook}_{bar_ts}_{direction.upper()}"


# ── Idempotency: Intent Insert/Check ────────────────────────────────────────
def intent_exists(conn: sqlite3.Connection, intent_id: str) -> bool:
    """Check if an intent_id already exists in the database."""
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM order_intents WHERE intent_id = ?", (intent_id,))
    return cursor.fetchone()[0] > 0


def insert_intent(conn: sqlite3.Connection, intent_id: str, asset: str, direction: str, volume: float, sl: float, tp: float, entry_price: float, intent_data: dict, *,
                  expected_role: str) -> bool:
    """Atomic idempotent insert. False means primary-key duplicate.

    Enforces database identity and authenticated content integrity before
    touching the intent ledger; the baseline is updated externally after the
    DB commit.
    """
    role = verify_integrity_baseline(conn, _bound_file(conn), expected_role=expected_role)
    _require_current_schema(conn)
    if (not all(isinstance(v, str) and v.strip() for v in (intent_id, asset))
            or direction not in {"BUY", "SELL"} or not isinstance(intent_data, dict)):
        raise ValueError("intent identity and payload are malformed")
    if not all(_finite_number(v) for v in (volume, sl, tp, entry_price)):
        raise ValueError("intent numeric fields must be finite numeric values, not bool")
    try:
        conn.execute("BEGIN IMMEDIATE")
        now = datetime.now(timezone.utc).timestamp()
        conn.execute("""INSERT INTO order_intents
          (intent_id,asset,direction,volume,sl,tp,entry_price,intent_data,status,created_ts)
          VALUES(?,?,?,?,?,?,?,?,'pending',?)""",
          (intent_id,asset,direction,volume,sl,tp,entry_price,json.dumps(intent_data,sort_keys=True),now))
        new_hash = compute_integrity_hash(conn)
        conn.execute("COMMIT")
        # Publish the authenticated baseline externally after the DB commit.
        _advance_integrity_baseline(_bound_file(conn), role, new_hash)
        return True
    except sqlite3.IntegrityError:
        if conn.in_transaction: conn.execute("ROLLBACK")
        return False
    except Exception:
        if conn.in_transaction: conn.execute("ROLLBACK")
        raise


# ── Audit Log ────────────────────────────────────────────────────────────────
def log_audit_event(
    conn: sqlite3.Connection,
    event_type: str,
    asset: Optional[str],
    ticket: Optional[int],
    result: str,
    detail: Optional[str] = None,
    spread_at_event: Optional[float] = None,
    sl_distance: Optional[float] = None,
    tick_broker_ts: Optional[float] = None,
    intent_id: Optional[str] = None,
    *,
    expected_role: str,
) -> str:
    """
    Log an audit event to broker_audit_log with HMAC-SHA256 immutability verification.
    Uses canonical JSON serialization from config.py for HMAC.
    Returns the event's HMAC-SHA256 signature.
    """
    _validate_connection_role(conn, expected_role=expected_role)
    _require_current_schema(conn)
    if (not isinstance(event_type, str) or not event_type.strip()
            or not isinstance(result, str) or not result.strip()
            or (asset is not None and not isinstance(asset, str))
            or (detail is not None and not isinstance(detail, str))
            or (intent_id is not None and (not isinstance(intent_id, str) or not intent_id.strip()))
            or (ticket is not None and (isinstance(ticket, bool) or not isinstance(ticket, int)))
            or any(value is not None and not _finite_number(value)
                   for value in (spread_at_event, sl_distance, tick_broker_ts))):
        raise ValueError("audit event fields are malformed")
    now = datetime.now(timezone.utc).timestamp()
    owns_transaction = not conn.in_transaction
    if owns_transaction:
        conn.execute("BEGIN IMMEDIATE")
    previous = conn.execute("SELECT hmac_sha256 FROM broker_audit_log ORDER BY id DESC LIMIT 1").fetchone()
    previous_signature = previous[0] if previous else ""

    # Build event payload using canonical serialization
    audit_payload = {
        "event_type": event_type,
        "asset": asset,
        "ticket": ticket,
        "result": result,
        "detail": detail or "",
        "spread_at_event": spread_at_event or 0.0,
        "sl_distance": sl_distance or 0.0,
        "tick_broker_ts": tick_broker_ts or 0.0,
        "event_ts": now,
        "intent_id": intent_id,
        "audit_prev_hash": previous_signature,
        "signature_version": 2,
    }

    # Use canonical payload + sign_payload from config (single HMAC implementation)
    signature = sign_payload(audit_payload)

    # Insert audit log
    conn.execute(
        """INSERT INTO broker_audit_log
           (intent_id, event_type, asset, ticket, result, detail, spread_at_event, sl_distance,
            tick_broker_ts, event_ts, hmac_sha256, created_ts, audit_prev_hash, signature_version)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (intent_id, event_type, asset, ticket, result, detail, spread_at_event,
         sl_distance, tick_broker_ts, now, signature, now, previous_signature, 2)
    )
    if owns_transaction:
        conn.execute("COMMIT")
    return signature


def verify_audit_log(conn: sqlite3.Connection) -> bool:
    """Verify row HMACs and v2 append order; detects edits and interior deletion/reordering."""
    _require_current_schema(conn)
    previous_signature = ""
    for row in conn.execute("SELECT * FROM broker_audit_log ORDER BY id"):
        version = int(row["signature_version"])
        if version == 1:
            payload = {"event_type": row["event_type"], "asset": row["asset"],
                       "ticket": row["ticket"], "result": row["result"],
                       "detail": row["detail"] or "", "spread_at_event": row["spread_at_event"] or 0.0,
                       "sl_distance": row["sl_distance"] or 0.0,
                       "tick_broker_ts": row["tick_broker_ts"] or 0.0, "event_ts": row["event_ts"]}
            if not verify_hmac(payload, row["hmac_sha256"]):
                return False
        elif version == 2:
            if row["audit_prev_hash"] != previous_signature:
                return False
            payload = {"event_type": row["event_type"], "asset": row["asset"],
                       "ticket": row["ticket"], "result": row["result"],
                       "detail": row["detail"] or "", "spread_at_event": row["spread_at_event"] or 0.0,
                       "sl_distance": row["sl_distance"] or 0.0,
                       "tick_broker_ts": row["tick_broker_ts"] or 0.0, "event_ts": row["event_ts"],
                       "intent_id": row["intent_id"], "audit_prev_hash": row["audit_prev_hash"],
                       "signature_version": 2}
            if not verify_hmac(payload, row["hmac_sha256"]):
                return False
        else:
            return False
        previous_signature = row["hmac_sha256"]
    return True


# ── DEPRECATED: update_daily_risk_state ──────────────────────────────────────
def update_daily_risk_state(conn: sqlite3.Connection, drawn_today: float, total_dd_today: float,
                            equity_today: float, loss_streak: int, max_loss_streak: int,
                            trades_today: int, broker_date: str = None) -> None:
    """
    DEPRECATED: This function is forbidden. It allows destructive updates to trade counters
    and loss streak. Use update_daily_equity_only, record_closed_trade_outcome,
    and record_executed_trade instead.

    Raises NotImplementedError to enforce structural block.
    """
    raise NotImplementedError(
        "update_daily_risk_state is forbidden; it allows destructive updates to "
        "trade counters and loss streak. Use update_daily_equity_only (equity/PnL/lock only), "
        "record_closed_trade_outcome (atomic streak/cooldown/PnL), and "
        "record_executed_trade (increments trade cap)."
    )


# ── Connection factory ──────────────────────────────────────────────────────
def get_connection(db_path: str = None) -> sqlite3.Connection:
    """Get a connected SQLite connection with WAL mode."""
    conn = sqlite3.connect(db_path or _get_db_path())
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA cache_size=-4096")
    conn.row_factory = sqlite3.Row
    return conn


# ── Strict broker-date risk state APIs ───────────────────────────────────────
def _validate_broker_date(broker_date: str) -> str:
    from datetime import date
    try:
        parsed = date.fromisoformat(broker_date)
    except (TypeError, ValueError):
        raise ValueError("broker_trade_date must be YYYY-MM-DD supplied by broker")
    if parsed.isoformat() != broker_date:
        raise ValueError("broker_trade_date must be canonical YYYY-MM-DD")
    return broker_date


def _require_current_schema(conn: sqlite3.Connection) -> None:
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version != SCHEMA_VERSION:
        raise RuntimeError(f"database schema version {version} requires migration to {SCHEMA_VERSION}")


# ── Database-content integrity (B-18 R7) ─────────────────────────────────────
# The authoritative protected-state integrity baseline is authenticated and
# stored OUTSIDE the SQLite database by app.content_integrity
# (content_integrity_manifest.json under ~/.config/apex-1m/, HMAC-signed via
# the approved key custody in app.config). The append-only broker_audit_log is
# intentionally excluded from the integrity scope: it carries its own HMAC chain
# (verify_audit_log). trade_features is ML batch output, not risk state.
# Public mutations publish the new baseline externally after the DB commit;
# public reads verify it (verify_integrity_baseline) before trusting state.
# The legacy in-database state_integrity table from R6 is no longer read or
# written; an attacker modifying the database can no longer recompute and
# store a matching baseline inside the same file.


def _record_integrity(conn: sqlite3.Connection) -> None:
    """Publish the external authenticated integrity baseline for this connection.

    Backward-compatible helper retained for test seeding paths: tests write
    protected state directly via SQL and then call this to re-baseline before
    committing. The hash is computed on this connection so it reflects the
    current (possibly uncommitted) transaction state, then published to the
    external signed manifest. The authoritative baseline is never stored in
    the database itself.
    """
    db_path = _bound_file(conn)
    # Authoritative role comes from the signed identity manifest, not the
    # in-database cross-check row (which may be absent after a concurrent
    # enrollment where the winning thread's internal insert was not committed).
    canonical_path = _canonical_path(db_path)
    entry = _find_entry(_read_manifest(), canonical_path, _file_identity(canonical_path))
    role = entry.get("role") if entry is not None else None
    if role not in CLASSIFIED_DB_ROLES:
        raise DatabaseIdentityError(
            "database is unclassified; enroll it with an explicit role before "
            "recording an integrity baseline")
    validate_database_identity(conn, db_path, expected_role=role)
    new_hash = compute_integrity_hash(conn)
    # Commit before publishing so publish_integrity_baseline's separate
    # connection can observe the committed state and verify predecessor
    # continuity against the actual database contents.
    conn.commit()
    _advance_integrity_baseline(db_path, role, new_hash)


def _validate_connection_role(conn: sqlite3.Connection, *, expected_role: str) -> str:
    """Validate the identity of the file a connection is actually bound to.

    Connection-based APIs cannot be bypassed by handing in an existing
    SQLite connection: validation is bound to the live connection's backing
    file via PRAGMA database_list.
    """
    return validate_database_identity(conn, _bound_file(conn), expected_role=expected_role)


def _ensure_daily_columns(conn: sqlite3.Connection) -> None:
    existing = {r[1] for r in conn.execute("PRAGMA table_info(daily_risk_state)")}
    additions = {
        "account_day_start_equity": "REAL NOT NULL DEFAULT 0.0",
        "apex_day_start_equity": "REAL NOT NULL DEFAULT 0.0",
        "apex_realized_net_pnl": "REAL NOT NULL DEFAULT 0.0",
        "apex_floating_pnl": "REAL NOT NULL DEFAULT 0.0",
        "cooldown_until_broker_ts": "REAL NOT NULL DEFAULT 0.0",
        "locked": "INTEGER NOT NULL DEFAULT 0",
        "lock_reason": "TEXT NOT NULL DEFAULT ''",
        "closed_deals_count": "INTEGER NOT NULL DEFAULT 0",
    }
    for name, declaration in additions.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE daily_risk_state ADD COLUMN {name} {declaration}")

def _ensure_processed_deal_columns(conn: sqlite3.Connection) -> None:
    info = list(conn.execute("PRAGMA table_info(processed_deals)"))
    # Older foundation builds declared deal_id as INTEGER PRIMARY KEY, which prevents
    # opaque/string broker IDs. Rebuild transactionally while preserving existing rows.
    deal_col = next((r for r in info if r[1] == "deal_id"), None)
    if deal_col and str(deal_col[2]).upper() == "INTEGER" and int(deal_col[5]) == 1:
        conn.execute("ALTER TABLE processed_deals RENAME TO processed_deals_legacy")
        conn.execute("""CREATE TABLE processed_deals (
            deal_id TEXT PRIMARY KEY, broker_trade_date TEXT NOT NULL, processed_ts REAL NOT NULL,
            net_pnl REAL NOT NULL, ticket INTEGER NOT NULL DEFAULT 0, asset TEXT NOT NULL DEFAULT '',
            trade_id TEXT NOT NULL DEFAULT '', is_trade_complete INTEGER NOT NULL DEFAULT 0)""")
        old_cols = {r[1] for r in conn.execute("PRAGMA table_info(processed_deals_legacy)")}
        fields = ["deal_id", "broker_trade_date", "processed_ts", "net_pnl"]
        optional = {"ticket": "0", "asset": "''", "trade_id": "''", "is_trade_complete": "0"}
        select_expr = [f'CAST(deal_id AS TEXT)' if f == "deal_id" else f for f in fields]
        for col, default in optional.items():
            select_expr.append(col if col in old_cols else default)
        rows = conn.execute("SELECT " + ",".join(select_expr) + " FROM processed_deals_legacy").fetchall()
        conn.executemany("INSERT OR IGNORE INTO processed_deals VALUES(?,?,?,?,?,?,?,?)", rows)
        conn.execute("DROP TABLE processed_deals_legacy")
    else:
        existing = {r[1] for r in info}
        additions = {"trade_id": "TEXT NOT NULL DEFAULT ''", "is_trade_complete": "INTEGER NOT NULL DEFAULT 0"}
        for name, declaration in additions.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE processed_deals ADD COLUMN {name} {declaration}")
    conn.execute("CREATE TABLE IF NOT EXISTS executed_trades (execution_id TEXT PRIMARY KEY, trade_id TEXT NOT NULL, broker_trade_date TEXT NOT NULL)")
    # Partial fills can have multiple execution IDs for one logical trade. Keep only
    # execution_id unique; logical trade counting is performed by an existence query.
    unique_trade_index = False
    for idx in conn.execute("PRAGMA index_list(executed_trades)"):
        if int(idx[2]):
            cols = [r[2] for r in conn.execute(f"PRAGMA index_info('{idx[1]}')")]
            if cols == ["trade_id"]:
                unique_trade_index = True
                break
    if unique_trade_index:
        conn.execute("ALTER TABLE executed_trades RENAME TO executed_trades_legacy")
        conn.execute("CREATE TABLE executed_trades (execution_id TEXT PRIMARY KEY, trade_id TEXT NOT NULL, broker_trade_date TEXT NOT NULL)")
        conn.execute("INSERT OR IGNORE INTO executed_trades SELECT execution_id,trade_id,broker_trade_date FROM executed_trades_legacy")
        conn.execute("DROP TABLE executed_trades_legacy")
    conn.execute("CREATE TABLE IF NOT EXISTS logical_trade_outcomes (trade_id TEXT PRIMARY KEY, broker_trade_date TEXT NOT NULL, accumulated_net_pnl REAL NOT NULL DEFAULT 0, completed INTEGER NOT NULL DEFAULT 0)")


def _row_to_dict(cursor, row) -> Optional[Dict[str, Any]]:
    """Convert a sqlite3.Row or tuple to dict using cursor description or row.keys()."""
    if row is None:
        return None
    if hasattr(row, "keys"):
        return {k: row[k] for k in row.keys()}
    if cursor.description:
        columns = [col[0] for col in cursor.description]
        return dict(zip(columns, row))
    return dict(row)


def get_daily_risk_state(conn: sqlite3.Connection, broker_trade_date: str, *,
                         expected_role: str) -> Optional[Dict[str, Any]]:
    broker_trade_date = _validate_broker_date(broker_trade_date)
    _require_current_schema(conn)
    _validate_connection_role(conn, expected_role=expected_role)
    verify_integrity_baseline(conn, _bound_file(conn), expected_role=expected_role)
    cursor = conn.execute("SELECT * FROM daily_risk_state WHERE id=1 AND trade_date=?", (broker_trade_date,))
    row = cursor.fetchone()
    return _row_to_dict(cursor, row)

def _validate_rollover_gap(current_date: str, broker_date: str, authorization: Optional[str]) -> None:
    """Forward rollover validation.

    Calendar-gap heuristics (weekend allowed, weekday-gap rejected) are removed:
    they were a substitute for authentication, not authentication itself. Date
    authority is established upstream by _require_date_authority; this function
    only enforces forward progression and the forward-window limit.
    """
    from datetime import date
    current = date.fromisoformat(current_date)
    target = date.fromisoformat(broker_date)
    gap = (target - current).days
    if gap <= 0:
        raise ValueError("broker_trade_date rollover must advance the broker calendar date")
    if gap > MAX_FORWARD_DATE_SKIP_DAYS:
        raise ValueError("broker_trade_date advance exceeds the permitted rollover window")


def _archive_daily_state(conn: sqlite3.Connection, row: sqlite3.Row, rollover_to: str,
                         authorization: Optional[str]) -> None:
    """Persist the outgoing day verbatim so a rollover cannot silently destroy risk history."""
    if row["trade_date"] in (None, "UNINITIALIZED"):
        return
    payload = {key: row[key] for key in row.keys()}
    conn.execute("""INSERT INTO daily_risk_state_history
        (trade_date,archived_ts,state_json,rollover_to,rollover_authorization)
        VALUES(?,?,?,?,?)""",
        (row["trade_date"], datetime.now(timezone.utc).timestamp(),
         json.dumps(payload, sort_keys=True, allow_nan=False), rollover_to,
         authorization.strip() if authorization else ""))


def _update_daily_equity_only_core(db_path: str, broker_date: str, current_equity: float,
                                   apex_floating_pnl: float, locked: bool, reason: str,
                                   account_day_start_equity: float = None,
                                   apex_day_start_equity: float = None,
                                   date_authority: BrokerDateAuthority = None,
                                   *, allow_synthetic: bool,
                                   expected_role: str) -> None:
    """Core equity/date update shared by production and simulation paths.

    The only difference between paths is `allow_synthetic`: the production
    path (False) rejects every authority origin including synthetic, while
    the SHADOW_SIM path (True) accepts test_only_synthetic authority.
    `expected_role` is the persistent database role this path is bound to;
    the shared core validates it inside the transaction before any state
    mutation, so no caller-supplied db_path can cross the boundary.
    Failed transitions leave persisted state unchanged; all writes are
    wrapped in a single BEGIN IMMEDIATE transaction.
    """
    broker_date = _validate_broker_date(broker_date)
    values = (current_equity, apex_floating_pnl)
    if not all(_finite_number(v) for v in values) or current_equity <= 0:
        raise ValueError("current_equity and apex_floating_pnl must be finite; equity must be positive")
    if not isinstance(locked, bool):
        raise ValueError("locked must be an explicit bool")
    if not isinstance(reason, str):
        raise ValueError("reason must be a string")
    role = None
    new_hash = None
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        # Validate the persistent database role and authenticated content
        # integrity inside the transaction and before any state mutation.
        # The authoritative identity is the externally signed manifest
        # (app.database_identity); the integrity baseline is stored outside
        # the database (app.content_integrity).
        role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
        row = conn.execute("SELECT * FROM daily_risk_state WHERE id=1").fetchone()
        current_date = row["trade_date"] if row else None
        if current_date not in (None, "UNINITIALIZED"):
            _validate_broker_date(current_date)
            if broker_date < current_date:
                raise ValueError("broker_trade_date rollback rejected; daily protections remain on the latest date")
        if row is None or current_date != broker_date:
            if (not _finite_number(account_day_start_equity) or not _finite_number(apex_day_start_equity) or
                account_day_start_equity <= 0 or apex_day_start_equity <= 0):
                raise ValueError("New broker date requires explicit positive account and APEX day-start equity")
            account_start = float(account_day_start_equity)
            apex_start = float(apex_day_start_equity)
            if apex_start > account_start + 1e-9:
                raise ValueError("APEX day-start equity cannot exceed account day-start equity")
            if abs(account_start - float(current_equity)) > float(current_equity) * MAX_DAY_START_EQUITY_DEVIATION_RATIO:
                raise ValueError("account day-start equity is inconsistent with observed account equity")
            _require_date_authority(date_authority, allow_synthetic=allow_synthetic)
            streak = 0
            cooldown = 0.0
            carry_locked = False
            carry_lock_reason = ""
            if row is not None and current_date not in (None, "UNINITIALIZED"):
                _validate_rollover_gap(current_date, broker_date, None)
                previous_apex = float(row["apex_day_start_equity"])
                if (previous_apex > 0 and abs(apex_start - previous_apex) >
                        previous_apex * MAX_DAY_START_EQUITY_DEVIATION_RATIO):
                    raise ValueError("APEX day-start equity changed beyond the permitted rollover deviation")
                _archive_daily_state(conn, row, broker_date,
                                     date_authority.reference if date_authority else "")
                streak = int(row["loss_streak"])
                cooldown = float(row["cooldown_until_broker_ts"])
                carry_locked = bool(row["locked"])
                carry_lock_reason = str(row["lock_reason"] or "")
            # A caller-controlled date transition must not clear an active lock. A lock
            # live on the outgoing day persists across the rollover; an unverified date
            # transition never initializes an unlocked daily state while a lock is live.
            # Loss streak and cooldown are carried forward per existing policy and are
            # not reset merely because the date changes.
            new_locked = carry_locked or bool(locked)
            new_lock_reason = carry_lock_reason if carry_locked else str(reason or "")
            conn.execute("DELETE FROM daily_risk_state WHERE id=1")
            conn.execute("""INSERT INTO daily_risk_state
                (id,trade_date,equity_at_day_start,drawn_today,total_dd_today,max_equity_today,min_equity_today,
                 last_update_ts,loss_streak,max_loss_streak,trades_today,account_day_start_equity,
                 apex_day_start_equity,apex_realized_net_pnl,apex_floating_pnl,cooldown_until_broker_ts,locked,
                 lock_reason,closed_deals_count)
                VALUES (1,?,?,0,0,?,?,0,?,?,0,?,?,0,?,?,?,?,0)""",
                (broker_date, account_start, float(current_equity), float(current_equity),
                 streak, streak, account_start, apex_start, float(apex_floating_pnl), cooldown,
                 int(new_locked), new_lock_reason))
        else:
            stored_account = float(row["account_day_start_equity"])
            stored_apex = float(row["apex_day_start_equity"])
            if stored_account > 0 and stored_apex > stored_account + 1e-9:
                raise ValueError("persisted APEX day-start equity exceeds account day-start equity")
            conn.execute("""UPDATE daily_risk_state SET apex_floating_pnl=?,
                drawn_today=-(apex_realized_net_pnl+?), total_dd_today=?,
                max_equity_today=MAX(max_equity_today,?), min_equity_today=CASE WHEN min_equity_today=0 THEN ? ELSE MIN(min_equity_today,?) END,
                locked=MAX(locked,?), lock_reason=CASE WHEN ?=1 THEN ? ELSE lock_reason END
                WHERE id=1 AND trade_date=?""",
                (float(apex_floating_pnl), float(apex_floating_pnl),
                 max(0.0, stored_account - float(current_equity)),
                 float(current_equity), float(current_equity), float(current_equity), int(bool(locked)),
                 int(bool(locked)), str(reason or ""), broker_date))
        new_hash = compute_integrity_hash(conn)
    # Publish the authenticated baseline externally after the DB commit.
    # The DB transaction and external publication are separate persistence
    # resources and cannot be committed atomically. If publication fails,
    # subsequent reads fail closed until controlled recovery.
    if new_hash is not None:
        _advance_integrity_baseline(db_path, role, new_hash)

def update_daily_equity_only(broker_date: str, current_equity: float, apex_floating_pnl: float,
                             locked: bool, reason: str, db_path: str = None,
                             account_day_start_equity: float = None,
                             apex_day_start_equity: float = None,
                             date_authority: BrokerDateAuthority = None) -> None:
    """Production date-transition path.

    Same-day equity updates proceed without date authority (no transition
    occurs). Any new-day initialization or rollover requires production
    broker-date authority, which is unavailable until B-17 is resolved.
    Synthetic authority is explicitly rejected on the production path,
    regardless of field values, broker identity, reference string, caller
    identity, or object construction method. Production date advancement
    remains fail-closed while B-17 is unresolved.
    """
    return _update_daily_equity_only_core(
        db_path or _get_db_path(), broker_date, current_equity, apex_floating_pnl,
        locked, reason, account_day_start_equity, apex_day_start_equity, date_authority,
        allow_synthetic=False,
        expected_role=DB_ROLE_PRODUCTION,
    )


def record_executed_trade(broker_date: str, execution_id: str = None, trade_id: str = None,
                          db_path: str = None, *, expected_role: str) -> int:
    """Count one logical trade once while recording every distinct confirmed fill ID."""
    broker_date = _validate_broker_date(broker_date)
    if not isinstance(execution_id, str) or not execution_id.strip() or not isinstance(trade_id, str) or not trade_id.strip():
        raise ValueError("non-empty execution_id and trade_id are required for idempotent execution counting")
    role = None
    new_hash = None
    result = None
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
        state = conn.execute("SELECT trades_today FROM daily_risk_state WHERE id=1 AND trade_date=?", (broker_date,)).fetchone()
        if state is None:
            raise RuntimeError("Daily state missing for broker date")
        existing_execution = conn.execute("SELECT trade_id,broker_trade_date FROM executed_trades WHERE execution_id=?", (execution_id,)).fetchone()
        if existing_execution is not None:
            if existing_execution["trade_id"] != trade_id or existing_execution["broker_trade_date"] != broker_date:
                raise RuntimeError("execution_id reused with conflicting trade/date")
            result = int(state["trades_today"])
        else:
            existing_trade = conn.execute("SELECT broker_trade_date FROM executed_trades WHERE trade_id=? LIMIT 1", (trade_id,)).fetchone()
            if existing_trade is not None and existing_trade["broker_trade_date"] != broker_date:
                raise RuntimeError("trade_id reused across broker trade dates")
            is_new_logical_trade = existing_trade is None
            if is_new_logical_trade and int(state["trades_today"]) >= 5:
                raise RuntimeError("five-executed-trade cap reached")
            conn.execute("INSERT INTO executed_trades(execution_id,trade_id,broker_trade_date) VALUES(?,?,?)",
                         (execution_id, trade_id, broker_date))
            if is_new_logical_trade:
                conn.execute("UPDATE daily_risk_state SET trades_today=trades_today+1 WHERE id=1 AND trade_date=?",
                         (broker_date,))
            new_hash = compute_integrity_hash(conn)
            result = int(conn.execute("SELECT trades_today FROM daily_risk_state WHERE id=1").fetchone()[0])
    if new_hash is not None:
        _advance_integrity_baseline(db_path, role, new_hash)
    return result


def record_closed_trade_outcome(broker_date: str, deal_id: str, trade_id: str, net_pnl: float,
                                broker_ts: float, is_trade_complete: bool,
                                db_path: str = None, ticket: int = 0, asset: str = "",
                                *, gross_pnl: float = None, commission_pnl: float = None,
                                swap_pnl: float = None, fees_pnl: float = None,
                                slippage_pnl: float = None, currency: str = None,
                                pnl_unit: str = None, expected_role: str) -> dict:
    """Idempotently aggregate unique closing deals. net_pnl must already be net of
    commission, swap, fees, and realized slippage exactly once in this signed net amount.
    This function never adds costs again. The logical trade must already exist in the
    executed_trades ledger for its entry broker date; a position opened on an earlier
    broker date books its closing PnL on the supplied closing date. Loss streak updates
    only on completion.
    """
    import math
    broker_date = _validate_broker_date(broker_date)
    if not isinstance(deal_id, str) or not deal_id.strip() or not isinstance(trade_id, str) or not trade_id.strip():
        raise ValueError("non-empty deal_id and trade_id are required")
    if not _finite_number(net_pnl) or not _finite_number(broker_ts) or broker_ts <= 0:
        raise ValueError("net_pnl and broker_ts must be finite; broker_ts must be positive")
    if not isinstance(is_trade_complete, bool):
        raise ValueError("is_trade_complete must be an explicit bool")
    if isinstance(ticket, bool) or not isinstance(ticket, int):
        raise ValueError("ticket must be an integer identifier, not bool")
    components = (gross_pnl, commission_pnl, swap_pnl, fees_pnl, slippage_pnl)
    supplied = [value is not None for value in components]
    if any(supplied) and not all(supplied):
        raise ValueError("gross PnL and every signed cost component must be supplied together")
    if all(supplied):
        if not all(_finite_number(value) for value in components):
            raise ValueError("deal PnL components must be finite numeric values, not bool")
        if not isinstance(currency, str) or not currency.strip() or pnl_unit != "account_currency":
            raise ValueError("component accounting requires currency and pnl_unit='account_currency'")
        expected_net = gross_pnl + commission_pnl + swap_pnl + fees_pnl + slippage_pnl
        if not math.isclose(expected_net, net_pnl, rel_tol=0.0, abs_tol=1e-8):
            raise ValueError("net_pnl must equal gross plus signed component amounts exactly once")
    role = None
    new_hash = None
    result = None
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
        cursor = conn.execute("SELECT * FROM daily_risk_state WHERE id=1 AND trade_date=?",
                             (broker_date,))
        state = cursor.fetchone()
        if state is None:
            raise RuntimeError("Daily state missing for broker date; initialize day-start equity first")
        logical_trade = conn.execute("SELECT broker_trade_date FROM executed_trades WHERE trade_id=? LIMIT 1",
                                     (trade_id,)).fetchone()
        if logical_trade is None:
            raise RuntimeError("closing deal does not match a recorded executed logical trade")
        opened_broker_date = str(logical_trade["broker_trade_date"])
        if opened_broker_date > broker_date:
            raise RuntimeError("closing deal broker date precedes the recorded entry date")
        existing_deal = conn.execute("SELECT * FROM processed_deals WHERE deal_id=?", (deal_id,)).fetchone()
        if existing_deal is not None:
            expected_components = tuple(float(value) for value in components) if all(supplied) else (None,) * 5
            stored_components = tuple(existing_deal[name] for name in
                                      ("gross_pnl", "commission_pnl", "swap_pnl", "fees_pnl", "slippage_pnl"))
            component_match = all(
                (a is None and b is None) or
                (a is not None and b is not None and math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-12))
                for a, b in zip(stored_components, expected_components))
            same = (existing_deal["broker_trade_date"] == broker_date and
                    math.isclose(float(existing_deal["net_pnl"]), float(net_pnl), rel_tol=0, abs_tol=1e-12) and
                    int(existing_deal["ticket"]) == int(ticket) and existing_deal["asset"] == str(asset) and
                    existing_deal["trade_id"] == trade_id and int(existing_deal["is_trade_complete"]) == int(is_trade_complete)
                    and component_match and existing_deal["currency"] == (currency if all(supplied) else None)
                    and existing_deal["pnl_unit"] == (pnl_unit if all(supplied) else None))
            if same:
                return {"duplicate": True, "state": _row_to_dict(cursor, state)}
            raise RuntimeError("deal_id reused with conflicting broker deal data")
        prior_outcome = conn.execute("SELECT completed FROM logical_trade_outcomes WHERE trade_id=?", (trade_id,)).fetchone()
        if prior_outcome is not None and int(prior_outcome["completed"]):
            raise RuntimeError("logical trade is already complete; refusing additional closing deal")
        conn.execute("""INSERT INTO processed_deals
            (deal_id,broker_trade_date,processed_ts,net_pnl,ticket,asset,trade_id,is_trade_complete,
             gross_pnl,commission_pnl,swap_pnl,fees_pnl,slippage_pnl,currency,pnl_unit)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (deal_id, broker_date, float(broker_ts), float(net_pnl), int(ticket), str(asset),
             trade_id, int(is_trade_complete), *(tuple(float(value) for value in components)
                 if all(supplied) else (None, None, None, None, None)),
             currency if all(supplied) else None, pnl_unit if all(supplied) else None))
        conn.execute("""INSERT INTO logical_trade_outcomes
                        (trade_id,broker_trade_date,accumulated_net_pnl,completed,
                         opened_broker_trade_date,opened_broker_ts,last_deal_broker_ts)
                        VALUES(?,?,?,0,?,0,?) ON CONFLICT(trade_id) DO UPDATE SET
                        accumulated_net_pnl=logical_trade_outcomes.accumulated_net_pnl+excluded.accumulated_net_pnl,
                        last_deal_broker_ts=excluded.last_deal_broker_ts""",
                     (trade_id, opened_broker_date, float(net_pnl), opened_broker_date, float(broker_ts)))
        conn.execute("UPDATE daily_risk_state SET apex_realized_net_pnl=apex_realized_net_pnl+?,closed_deals_count=closed_deals_count+1 WHERE id=1 AND trade_date=?",
                     (float(net_pnl), broker_date))
        if is_trade_complete:
            outcome = conn.execute("SELECT accumulated_net_pnl,completed FROM logical_trade_outcomes WHERE trade_id=?", (trade_id,)).fetchone()
            if outcome["completed"]:
                raise RuntimeError("logical trade already marked complete")
            final_pnl = float(outcome["accumulated_net_pnl"])
            streak = int(state["loss_streak"])
            if final_pnl < 0:
                streak += 1
            else:
                streak = 0
            max_streak = max(int(state["max_loss_streak"]), streak)
            cooldown = float(broker_ts) + 1800.0 if streak >= 3 else float(state["cooldown_until_broker_ts"])
            conn.execute("UPDATE logical_trade_outcomes SET completed=1 WHERE trade_id=?", (trade_id,))
            conn.execute("UPDATE daily_risk_state SET loss_streak=?,max_loss_streak=?,cooldown_until_broker_ts=? WHERE id=1 AND trade_date=?",
                         (streak, max_streak, cooldown, broker_date))
        cursor = conn.execute("SELECT * FROM daily_risk_state WHERE id=1 AND trade_date=?", (broker_date,))
        updated = cursor.fetchone()
        new_hash = compute_integrity_hash(conn)
        result = {"duplicate": False, "state": _row_to_dict(cursor, updated)}
    if new_hash is not None:
        _advance_integrity_baseline(db_path, role, new_hash)
    return result


def reserve_apex_position(intent_id: str, asset: str, direction: str, request_fingerprint: str,
                          broker_date: str, broker_ts: float, expires_broker_ts: float,
                          db_path: str = None, *, expected_role: str) -> bool:
    """Atomically claim the sole slot; only an unsubmitted claim can expire."""
    broker_date = _validate_broker_date(broker_date)
    if (not all(isinstance(v, str) and v.strip() for v in (intent_id, asset, request_fingerprint))
            or direction not in {"BUY", "SELL"}
            or not _finite_number(broker_ts) or not _finite_number(expires_broker_ts)
            or broker_ts <= 0 or expires_broker_ts <= broker_ts):
        raise ValueError("invalid position reservation inputs")
    role = None
    new_hash = None
    result = None
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
        conn.execute("DELETE FROM position_reservations WHERE slot=1 AND state='reserved' AND expires_broker_ts<=?",
                     (float(broker_ts),))
        row = conn.execute("SELECT * FROM position_reservations WHERE slot=1").fetchone()
        if row is not None:
            result = (row["intent_id"] == intent_id and row["asset"] == asset
                    and row["direction"] == direction and row["broker_trade_date"] == broker_date
                    and row["request_fingerprint"] == request_fingerprint)
        else:
            conn.execute("""INSERT INTO position_reservations
                (slot,intent_id,asset,direction,request_fingerprint,broker_trade_date,
                 created_broker_ts,expires_broker_ts,state)
                VALUES(1,?,?,?,?,?,?,?,'reserved')""",
                (intent_id, asset, direction, request_fingerprint, broker_date,
                 float(broker_ts), float(expires_broker_ts)))
            new_hash = compute_integrity_hash(conn)
            result = True
    if new_hash is not None:
        _advance_integrity_baseline(db_path, role, new_hash)
    return result


def transition_position_reservation(intent_id: str, new_state: str, db_path: str = None,
                                    *, expected_role: str) -> None:
    """Monotonic claim transition. Submitted/open claims need reconciliation to release."""
    if not isinstance(intent_id, str) or not intent_id.strip() or new_state not in {"submitted", "open"}:
        raise ValueError("invalid reservation transition")
    role = None
    new_hash = None
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
        row = conn.execute("SELECT state FROM position_reservations WHERE intent_id=?", (intent_id,)).fetchone()
        allowed = {"reserved": {"submitted"}, "submitted": {"open"}}
        if row is None or new_state not in allowed.get(row["state"], set()):
            raise RuntimeError("invalid or non-monotonic position reservation transition")
        conn.execute("UPDATE position_reservations SET state=? WHERE intent_id=?", (new_state, intent_id))
        new_hash = compute_integrity_hash(conn)
    if new_hash is not None:
        _advance_integrity_baseline(db_path, role, new_hash)


def release_unsubmitted_reservation(intent_id: str, db_path: str = None,
                                    *, expected_role: str) -> bool:
    """Release only an unsubmitted claim; a timeout after dispatch cannot free the slot."""
    role = None
    new_hash = None
    result = None
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
        cur = conn.execute("DELETE FROM position_reservations WHERE intent_id=? AND state='reserved'",
                           (intent_id,))
        new_hash = compute_integrity_hash(conn)
        result = cur.rowcount == 1
    if new_hash is not None:
        _advance_integrity_baseline(db_path, role, new_hash)
    return result


def release_reservation_after_reconciliation(intent_id: str, reconciliation_reference: str,
                                             broker_ts: float, db_path: str = None,
                                             *, expected_role: str) -> bool:
    """Release a dispatched (submitted/open) claim only on explicit trusted broker evidence.

    A timeout must never free a dispatched claim. Caller-supplied strings,
    UUIDs, references, booleans or assertions are NEVER treated as broker
    evidence on the production path: production has no authorized broker
    evidence source (G1 BLOCKED) and this function fails closed there.

    In SHADOW_SIM the release remains available as an explicitly synthetic,
    simulation-only path; it is never presented as broker-authenticated.

    Replay protection: a reconciliation_reference consumed for one intent
    cannot be reused for a different intent.
    """
    if not isinstance(intent_id, str) or not intent_id.strip():
        raise ValueError("intent_id must be a non-empty string")
    if (not isinstance(reconciliation_reference, str) or not reconciliation_reference.strip()
            or len(reconciliation_reference) > 200):
        raise ValueError("a trusted reconciliation_reference of at most 200 characters is required")
    if not _finite_number(broker_ts) or broker_ts <= 0:
        raise ValueError("broker_ts must be finite positive broker epoch seconds")
    role = None
    new_hash = None
    result = None
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
        # Production fails closed: no broker evidence source exists (G1 BLOCKED).
        if role == DB_ROLE_PRODUCTION or expected_role == DB_ROLE_PRODUCTION:
            conn.execute("ROLLBACK") if conn.in_transaction else None
            return False
        row = conn.execute("SELECT * FROM position_reservations WHERE intent_id=?", (intent_id,)).fetchone()
        if row is None:
            result = False
        elif row["state"] not in {"submitted", "open"}:
            raise RuntimeError("only submitted/open claims require broker reconciliation; "
                               "use release_unsubmitted_reservation for an unsubmitted claim")
        else:
            # Replay protection: reference already consumed for a different intent.
            prior = conn.execute(
                "SELECT intent_id FROM reservation_reconciliation_evidence WHERE reference=?",
                (reconciliation_reference.strip(),)).fetchone()
            if prior is not None and prior["intent_id"] != intent_id:
                raise ValueError("reconciliation_reference replayed for a different intent")
            log_audit_event(conn, "RESERVATION_RECONCILED", row["asset"], None, "SUCCESS",
                            detail="broker-confirmed absent (%s): %s" % (row["state"], reconciliation_reference.strip()),
                            tick_broker_ts=float(broker_ts), intent_id=intent_id,
                            expected_role=expected_role)
            conn.execute("DELETE FROM position_reservations WHERE intent_id=?", (intent_id,))
            conn.execute("""INSERT OR REPLACE INTO reservation_reconciliation_evidence
                            (reference, intent_id, consumed_ts) VALUES (?,?,?)""",
                        (reconciliation_reference.strip(), intent_id, float(broker_ts)))
            new_hash = compute_integrity_hash(conn)
            result = True
    if new_hash is not None:
        _advance_integrity_baseline(db_path, role, new_hash)
    return result


def get_unresolved_logical_trades(conn: sqlite3.Connection, *,
                                  expected_role: str) -> List[Dict[str, Any]]:
    """Logical trades with partial closing deals that are not yet marked complete.

    Enforces database identity and verifies content integrity before returning
    state.
    """
    _validate_connection_role(conn, expected_role=expected_role)
    _require_current_schema(conn)
    verify_integrity_baseline(conn, _bound_file(conn), expected_role=expected_role)
    cursor = conn.execute("""SELECT trade_id,broker_trade_date,opened_broker_trade_date,opened_broker_ts,
                                 accumulated_net_pnl,last_deal_broker_ts,completed
                          FROM logical_trade_outcomes WHERE completed=0 ORDER BY trade_id""")
    rows = cursor.fetchall()
    return [_row_to_dict(cursor, row) for row in rows]


# ── Future broker evidence boundary (G1 BLOCKED) ─────────────────────────────
# A genuine broker-originated position snapshot. A Pydantic model or locally
# signed snapshot is NOT proof of broker provenance. The production verifier
# below fails closed until an authorized, genuine broker evidence source
# exists. SHADOW_SIM never uses this as proof.
@dataclass(frozen=True)
class BrokerPositionSnapshot:
    """Future broker evidence contract (G1 BLOCKED)."""
    account_id: str
    intent_id: str
    symbol: str
    magic: int
    position_ticket: Optional[int] = None
    open_volume: float = 0.0
    broker_ts: float = 0.0
    provenance: str = ""


def verify_broker_position_snapshot(snapshot: Any, *, expected_role: str = None) -> bool:
    """Verify broker-originated evidence. Fails closed in all cases until G1.

    No locally fabricated HMAC, UUID, reference, boolean or Pydantic model
    is accepted as proof of broker origin.
    """
    if not isinstance(snapshot, BrokerPositionSnapshot):
        raise ValueError("broker evidence must be a BrokerPositionSnapshot")
    # G1 remains BLOCKED: no genuine broker evidence source exists.
    raise ValueError(
        "broker position snapshot verifier is not implemented; "
        "G1 broker integration remains BLOCKED"
    )


__all__ = ["ApexDB", "init_db", "reconcile_on_restart", "make_intent_id", "intent_exists",
           "insert_intent", "log_audit_event", "verify_audit_log", "get_connection",
           "get_daily_risk_state", "update_daily_equity_only", "record_executed_trade",
           "record_closed_trade_outcome", "reserve_apex_position",
           "transition_position_reservation", "release_unsubmitted_reservation",
           "release_reservation_after_reconciliation", "get_unresolved_logical_trades",
           "BrokerPositionSnapshot", "verify_broker_position_snapshot"]
