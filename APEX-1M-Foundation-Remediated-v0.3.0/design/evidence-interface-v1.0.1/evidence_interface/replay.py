"""SQLite replay ledger with explicit bootstrap, CAS sequence and fail-closed checkpoint."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from .enums import FailureCode
from .models import PriorStreamState
from .canonicalization import parse_timestamp
from .sequence import stream_identity
from .anchor import AnchorState


class RecoveryRequired(RuntimeError):
    pass


class CheckpointDurabilityError(RecoveryRequired):
    """Raised when a checkpoint file was replaced but directory durability
    could not be confirmed. The checkpoint is visible at its path but may
    not survive a power loss because the directory entry update was not
    fsynced.

    Fail closed: do not report successful durability when the directory
    fsync failed. The caller must treat the checkpoint state as uncertain.
    """
    def __init__(self, message, path=None, operation=None):
        super().__init__(message)
        self.path = path
        self.operation = operation


@dataclass(frozen=True)
class ReplayResult:
    accepted: bool
    failure: FailureCode = None
    stream_id: str = ""
    high_watermark: int = 0


class ReplayStore:
    """Synthetic/offline persistence primitive; no production storage claim is made."""
    def __init__(self, db_path, checkpoint_path=None, *, anchor):
        if anchor is None or not all(callable(getattr(anchor, name, None)) for name in ("read", "initialize", "advance")):
            raise RecoveryRequired("independent monotonic anchor is mandatory")
        self.db_path = Path(db_path)
        self.anchor = anchor
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else self.db_path.with_suffix(self.db_path.suffix + ".checkpoint.json")
        if not self.db_path.is_file() or not self.checkpoint_path.is_file():
            raise RecoveryRequired("database or checkpoint missing; initialization is not inferred")
        self._migrate_clock_provenance()
        self._verify_existing()

    @classmethod
    def initialize_synthetic_test_store(cls, db_path, checkpoint_path=None, *, anchor):
        """Explicit fixture-only genesis; never used by validation/recovery code."""
        if anchor is None or not all(callable(getattr(anchor, name, None)) for name in ("read", "initialize", "advance")):
            raise RecoveryRequired("independent monotonic anchor is mandatory")
        db = Path(db_path)
        cp = Path(checkpoint_path) if checkpoint_path else db.with_suffix(db.suffix + ".checkpoint.json")
        if db.exists() or cp.exists():
            raise RecoveryRequired("refusing to replace existing replay state")
        db.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db))
        try:
            conn.executescript("""
              PRAGMA journal_mode=WAL;
              PRAGMA synchronous=FULL;
              CREATE TABLE records(
                stream_id TEXT NOT NULL, sequence INTEGER NOT NULL,
                evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
                content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
                broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
                clock_source_id TEXT, clock_sample_id TEXT, clock_uncertainty_ms REAL,
                UNIQUE(stream_id, sequence), UNIQUE(stream_id, evidence_id),
                UNIQUE(stream_id, capture_id));
              CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
              CREATE TABLE recovery_nonces(nonce TEXT PRIMARY KEY, permit_id TEXT UNIQUE NOT NULL, transition_id TEXT NOT NULL);
              INSERT INTO recovery_state VALUES(1,'INITIAL',0,NULL,0,NULL);
            """)
            conn.commit()
        finally:
            conn.close()
        store = object.__new__(cls)
        store.db_path, store.checkpoint_path, store.anchor = db, cp, anchor
        digest = store._database_digest()
        store._write_checkpoint(digest)
        if not anchor.initialize(digest):
            raise RecoveryRequired("external anchor refused explicit synthetic genesis")
        return cls(db, cp, anchor=anchor)

    def _connect(self):
        c = sqlite3.connect(str(self.db_path), timeout=10, isolation_level=None)
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=FULL")
        return c

    def _database_digest(self, conn=None):
        owned = conn is None
        c = self._connect() if owned else conn
        try:
            rows = c.execute("SELECT stream_id,sequence,evidence_id,capture_id,content_hash,payload_sha256,capture_timestamp,broker_trade_date,validation_timestamp, clock_source_id, clock_sample_id, clock_uncertainty_ms FROM records ORDER BY stream_id,sequence").fetchall()
            state = c.execute("SELECT state,generation,proof_sha256,proof_highwater,transition_id FROM recovery_state WHERE singleton=1").fetchone()
            nonces = c.execute("SELECT nonce,permit_id,transition_id FROM recovery_nonces ORDER BY nonce").fetchall()
            if state is None:
                raise RecoveryRequired("recovery state missing")
            raw = json.dumps([rows, state, nonces], ensure_ascii=True, separators=(",", ":"), sort_keys=False).encode("ascii")
            return hashlib.sha256(raw).hexdigest()
        finally:
            if owned: c.close()

    def _read_checkpoint(self):
        try:
            obj = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise RecoveryRequired("checkpoint unreadable") from exc
        if not isinstance(obj, dict) or set(obj) != {"schema_version", "database_sha256"} or obj.get("schema_version") != "1":
            raise RecoveryRequired("checkpoint schema invalid")
        if not isinstance(obj.get("database_sha256"), str) or len(obj["database_sha256"]) != 64:
            raise RecoveryRequired("checkpoint digest invalid")
        return obj

    def _verify_existing(self):
        try:
            actual = self._database_digest()
        except sqlite3.DatabaseError as exc:
            raise RecoveryRequired("database corrupt or schema missing") from exc
        checkpoint = self._read_checkpoint()
        try:
            anchor = self.anchor.read()
        except Exception as exc:
            raise RecoveryRequired("external anchor unavailable") from exc
        if not isinstance(anchor, AnchorState) or not hmac.compare_digest(actual, checkpoint["database_sha256"]) or not hmac.compare_digest(actual, anchor.database_sha256):
            raise RecoveryRequired("database, checkpoint and external anchor differ")

    def _anchor_snapshot(self):
        try:
            anchor = self.anchor.read()
        except Exception as exc:
            raise RecoveryRequired("external anchor unavailable") from exc
        if not isinstance(anchor, AnchorState) or type(anchor.generation) is not int or anchor.generation < 0 or not isinstance(anchor.database_sha256, str):
            raise RecoveryRequired("external anchor state invalid")
        return anchor

    def _advance_anchor(self, prior, digest):
        try:
            return self.anchor.advance(prior.generation, prior.database_sha256, digest)
        except RecoveryRequired:
            # Let typed recovery exceptions (including CheckpointDurabilityError
            # and AnchorDurabilityError) propagate without wrapping, so callers
            # can distinguish durability failures from generic anchor failures.
            raise
        except Exception as exc:
            raise RecoveryRequired("external anchor update failed") from exc

    def _write_checkpoint(self, digest):
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.checkpoint_path.with_name(self.checkpoint_path.name + ".pending")
        data = json.dumps({"schema_version": "1", "database_sha256": digest}, sort_keys=True, separators=(",", ":")) + "\n"
        with tmp.open("w", encoding="utf-8") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(str(tmp), str(self.checkpoint_path))
        try:
            fd = os.open(str(self.checkpoint_path.parent), os.O_RDONLY)
            try: os.fsync(fd)
            finally: os.close(fd)
        except OSError as exc:
            # The atomic os.replace() already completed and the file content
            # is durable via the preceding file fsync. However, the directory
            # entry update may not survive a power loss. Fail closed: do not
            # report successful durability when directory fsync failed.
            raise CheckpointDurabilityError(
                "checkpoint directory fsync failed after replacement; "
                "durability unconfirmed",
                path=str(self.checkpoint_path), operation="directory_fsync") from exc

    def _fault(self, _point):
        """Overridden only by deterministic test subclasses for crash-boundary injection."""

    def consume(self, envelope, *, validated_at):
        """Reject direct persistence; use validate_and_consume_evidence() instead."""
        return ReplayResult(False, FailureCode.INVALID_CONFIGURATION, "")

    def _persist_validated(self, envelope, *, validated_at, clock_sample=None):
        """Persist an envelope after the caller's validation pipeline accepts it.

        TRUST BOUNDARY: this private method is not an authorization boundary.
        Python code executing in this process is trusted and can call private methods.
        Do not expose ReplayStore to untrusted plugins or extensions. External input
        must enter through validate_and_consume_evidence(), which verifies schema,
        identity, freshness, sequence, completeness and provenance before persistence.
        clock_source_id, clock_sample_id and clock_uncertainty_ms from the single
        trusted sample are persisted atomically with the replay event so an
        investigator can reconstruct which host clock authority authorized the event.
        Direct callers that omit clock_sample record NULL provenance (used by
        direct-persistence probes and legacy fixtures); the validation pipeline
        always supplies the trusted sample.
        """
        clock_source = clock_sample.source_id if clock_sample is not None else None
        clock_sample_id = clock_sample.sample_id if clock_sample is not None else None
        clock_uncertainty_ms = clock_sample.uncertainty_ms if clock_sample is not None else None
        sid = ""
        conn = None
        try:
            from .models import EvidenceEnvelope
            from .canonicalization import canonical_json
            from .provenance import envelope_to_mapping
            from .schema import parse_envelope
            from .policy import reference_policy
            if not isinstance(envelope, EvidenceEnvelope):
                return ReplayResult(False, FailureCode.INVALID_SCHEMA, sid)
            parsed, parse_failures = parse_envelope(canonical_json(envelope_to_mapping(envelope)), reference_policy())
            if parsed is None:
                code = next((FailureCode[name] for name in parse_failures if name in FailureCode.__members__), FailureCode.INVALID_SCHEMA)
                return ReplayResult(False, code, sid)
            envelope = parsed
            sid = stream_identity(envelope)
            try:
                parse_timestamp(validated_at)
            except (ValueError, TypeError):
                return ReplayResult(False, FailureCode.INVALID_TIMESTAMP, sid)
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            current = self._database_digest(conn)
            checkpoint = self._read_checkpoint()
            prior_anchor = self._anchor_snapshot()
            if not hmac.compare_digest(current, checkpoint["database_sha256"]) or not hmac.compare_digest(current, prior_anchor.database_sha256):
                conn.rollback(); return ReplayResult(False, FailureCode.RECOVERY_REQUIRED, sid)
            state = conn.execute("SELECT state FROM recovery_state WHERE singleton=1").fetchone()
            if state is None or state[0] != "READY":
                conn.rollback(); return ReplayResult(False, FailureCode.RECOVERY_REQUIRED, sid)
            row = conn.execute("SELECT sequence,capture_timestamp,broker_trade_date,validation_timestamp FROM records WHERE stream_id=? ORDER BY sequence DESC LIMIT 1", (sid,)).fetchone()
            high = row[0] if row else 0
            duplicate = conn.execute("SELECT 1 FROM records WHERE stream_id=? AND evidence_id=?", (sid, envelope.evidence_id)).fetchone()
            if duplicate:
                conn.rollback(); return ReplayResult(False, FailureCode.DUPLICATE_EVIDENCE_ID, sid, high)
            duplicate = conn.execute("SELECT 1 FROM records WHERE stream_id=? AND capture_id=?", (sid, envelope.capture_id)).fetchone()
            if duplicate:
                conn.rollback(); return ReplayResult(False, FailureCode.DUPLICATE_CAPTURE_ID, sid, high)
            payload_digest = hashlib.sha256(envelope.payload_json.encode("utf-8")).hexdigest()
            if envelope.sequence_number <= high:
                conn.rollback(); return ReplayResult(False, FailureCode.SEQUENCE_ROLLBACK, sid, high)
            if envelope.sequence_number != high + 1:
                conn.rollback(); return ReplayResult(False, FailureCode.SEQUENCE_GAP, sid, high)
            if row and (envelope.capture_timestamp <= row[1] or envelope.broker_trade_date < row[2]):
                conn.rollback(); return ReplayResult(False, FailureCode.SEQUENCE_ROLLBACK, sid, high)
            if row and parse_timestamp(validated_at) <= parse_timestamp(row[3]):
                conn.rollback(); return ReplayResult(False, FailureCode.SEQUENCE_ROLLBACK, sid, high)
            self._fault("before_write")
            conn.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (sid, envelope.sequence_number,
                envelope.evidence_id, envelope.capture_id, envelope.content_hash,
                payload_digest, envelope.capture_timestamp, envelope.broker_trade_date, validated_at,
                clock_source, clock_sample_id, clock_uncertainty_ms))
            self._fault("before_commit")
            conn.commit()
            self._fault("after_commit")
            digest = self._database_digest()
            self._write_checkpoint(digest)
            self._fault("after_checkpoint")
            if not self._advance_anchor(prior_anchor, digest):
                return ReplayResult(False, FailureCode.RECOVERY_REQUIRED, sid, envelope.sequence_number)
            self._fault("after_anchor")
            return ReplayResult(True, None, sid, envelope.sequence_number)
        except (ValueError, TypeError):
            if conn is not None and conn.in_transaction: conn.rollback()
            # Only the caller-supplied validated_at parse above is an input
            # timestamp error. Other type/value failures are persistence faults.
            return ReplayResult(False, FailureCode.PERSISTENCE_FAILURE, sid)
        except RecoveryRequired:
            if conn is not None and conn.in_transaction: conn.rollback()
            return ReplayResult(False, FailureCode.RECOVERY_REQUIRED, sid)
        except sqlite3.IntegrityError as exc:
            if conn is not None and conn.in_transaction: conn.rollback()
            # Preserve REPLAY_DETECTED for actual uniqueness collisions; do not
            # mislabel NOT NULL/CHECK/schema failures as replay attempts.
            if "UNIQUE constraint failed" in str(exc) or "PRIMARY KEY" in str(exc):
                return ReplayResult(False, FailureCode.REPLAY_DETECTED, sid)
            return ReplayResult(False, FailureCode.PERSISTENCE_FAILURE, sid)
        except (sqlite3.DatabaseError, OSError, RuntimeError):
            if conn is not None and conn.in_transaction: conn.rollback()
            return ReplayResult(False, FailureCode.PERSISTENCE_FAILURE, sid)
        finally:
            if conn is not None: conn.close()

    def _legacy_database_digest(self, conn=None) -> str:
        """Calculate the legacy 9-column digest (pre-provenance format).

        This must match the digest format used before the provenance
        migration: only the original nine records columns plus recovery
        state and nonces. Used to verify a legacy store before it is
        migrated, so a tampered database is never blessed.
        """
        owned = conn is None
        c = self._connect() if owned else conn
        try:
            rows = c.execute(
                "SELECT stream_id,sequence,evidence_id,capture_id,content_hash,"
                "payload_sha256,capture_timestamp,broker_trade_date,validation_timestamp "
                "FROM records ORDER BY stream_id,sequence"
            ).fetchall()
            state = c.execute(
                "SELECT state,generation,proof_sha256,proof_highwater,transition_id "
                "FROM recovery_state WHERE singleton=1"
            ).fetchone()
            nonces = c.execute(
                "SELECT nonce,permit_id,transition_id FROM recovery_nonces ORDER BY nonce"
            ).fetchall()
            if state is None:
                raise RecoveryRequired("recovery state missing")
            raw = json.dumps([rows, state, nonces], ensure_ascii=True,
                             separators=(",", ":")).encode("ascii")
            return hashlib.sha256(raw).hexdigest()
        finally:
            if owned: c.close()

    def _verify_legacy_schema(self, conn) -> None:
        """Verify the store has a recognizable legacy schema before migration.

        Refuses ambiguous, partial, or unexpected schemas (fail closed).
        Validates column names, types, NOT NULL, primary keys, UNIQUE
        constraints, and CHECK constraints against the authoritative legacy
        schema definition used by the pre-provenance store format.
        """
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        required = {"records", "recovery_state", "recovery_nonces"}
        if not required <= tables:
            raise RecoveryRequired("legacy schema missing required tables")

        # --- records table: legacy 9-column schema ---
        self._verify_table_structure(conn, "records", {
            "stream_id": ("TEXT", True, False),
            "sequence": ("INTEGER", True, False),
            "evidence_id": ("TEXT", True, False),
            "capture_id": ("TEXT", True, False),
            "content_hash": ("TEXT", True, False),
            "payload_sha256": ("TEXT", True, False),
            "capture_timestamp": ("TEXT", True, False),
            "broker_trade_date": ("TEXT", True, False),
            "validation_timestamp": ("TEXT", True, False),
        }, unique_constraints=[
            frozenset({"stream_id", "sequence"}),
            frozenset({"stream_id", "evidence_id"}),
            frozenset({"stream_id", "capture_id"}),
        ])

        # --- recovery_state table ---
        self._verify_table_structure(conn, "recovery_state", {
            "singleton": ("INTEGER", False, True),
            "state": ("TEXT", True, False),
            "generation": ("INTEGER", True, False),
            "proof_sha256": ("TEXT", False, False),
            "proof_highwater": ("INTEGER", True, False),
            "transition_id": ("TEXT", False, False),
        }, primary_key=["singleton"], check_conditions=["singleton=1"])

        # --- recovery_nonces table ---
        self._verify_table_structure(conn, "recovery_nonces", {
            "nonce": ("TEXT", False, True),
            "permit_id": ("TEXT", True, False),
            "transition_id": ("TEXT", True, False),
        }, primary_key=["nonce"], unique_constraints=[
            frozenset({"permit_id"}),
        ])

        row = conn.execute(
            "SELECT state FROM recovery_state WHERE singleton=1").fetchone()
        if row is None:
            raise RecoveryRequired("recovery state missing")

    def _verify_table_structure(self, conn, table, columns,
                                primary_key=None, unique_constraints=None,
                                check_conditions=None):
        """Verify a table's column names, types, NOT NULL, PK, UNIQUE, CHECK.

        Each entry in ``columns`` maps column name to a tuple of
        (expected_declared_type, expected_notnull, expected_primary_key).
        NOT NULL is satisfied either by an explicit NOT NULL constraint or
        by being a PRIMARY KEY column (SQLite implies NOT NULL for PK).
        """
        expected_names = set(columns)
        actual_rows = conn.execute("PRAGMA table_info(%s)" % table).fetchall()
        actual_columns = {row[1]: row for row in actual_rows}

        # Column names must match exactly: no missing, no extra columns.
        if set(actual_columns) != expected_names:
            raise RecoveryRequired(
                "legacy %s columns mismatch: expected %s, got %s" % (
                    table, sorted(expected_names), sorted(actual_columns)))

        for name, (expected_type, expected_notnull, expected_pk) in columns.items():
            row = actual_columns[name]
            cid, col_name, col_type, notnull, dflt_value, pk = row

            # Declared type must match (case-insensitive).
            if col_type.upper() != expected_type.upper():
                raise RecoveryRequired(
                    "legacy %s.%s type mismatch: expected %s, got %s" % (
                        table, name, expected_type, col_type))

            # NOT NULL: explicit flag or implied by PRIMARY KEY.
            actual_notnull = notnull == 1 or pk > 0
            expected_notnull_effective = expected_notnull or expected_pk
            if actual_notnull != expected_notnull_effective:
                raise RecoveryRequired(
                    "legacy %s.%s NOT NULL constraint mismatch: "
                    "expected %s, got %s" % (
                        table, name, expected_notnull_effective,
                        actual_notnull))

            # Primary key membership.
            is_pk = pk > 0
            expected_is_pk = name in (primary_key or [])
            if is_pk != expected_is_pk:
                raise RecoveryRequired(
                    "legacy %s.%s primary key membership mismatch" % (table, name))

        # Primary key column order (by pk sequence number).
        if primary_key:
            pk_rows = [row for row in actual_rows if row[5] > 0]
            pk_rows.sort(key=lambda r: r[5])
            pk_columns = [row[1] for row in pk_rows]
            if pk_columns != list(primary_key):
                raise RecoveryRequired(
                    "legacy %s primary key column order mismatch: "
                    "expected %s, got %s" % (table, list(primary_key), pk_columns))

        # UNIQUE constraint column sets.
        if unique_constraints is not None:
            actual_uniques = self._get_unique_constraints(conn, table)
            if set(actual_uniques) != set(unique_constraints):
                raise RecoveryRequired(
                    "legacy %s UNIQUE constraints mismatch: expected %s, got %s" % (
                        table, [sorted(s) for s in unique_constraints],
                        [sorted(s) for s in actual_uniques]))

        # CHECK constraints present in the table's CREATE SQL.
        if check_conditions is not None:
            self._verify_check_constraints_semantics(conn, table, check_conditions)

    def _verify_check_constraints_semantics(self, conn, table, check_conditions):
        """Verify CHECK constraints structurally, not by behavioral sampling.

        Behavioral testing (inserting a few sample values) is insufficient:
        a constraint like ``CHECK(singleton IN (0, 1))`` or
        ``CHECK(singleton != 2)`` accepts ``singleton = 1`` and rejects
        ``singleton = 2`` yet still permits other singleton values, breaking
        the invariant that recovery-state singleton must be exactly 1.

        A raw-regex scan of ``sqlite_master.sql`` is also insufficient:
        CHECK-like text can appear inside SQL string literals, comments,
        or quoted identifiers, and would be falsely matched as a real
        constraint.

        Instead, ALL CHECK expressions are extracted using a character-by-
        character SQL scanner that tracks state (normal code, single-quoted
        string, double-quoted identifier, block comment, line comment) so
        that only CHECK constraints in actual SQL code are recognized.
        Each extracted expression is compared against the canonical
        authorized form ``singleton = 1`` (with formatting variations such
        as quoted identifiers, whitespace, and case differences). Only
        exact structural matches are accepted; all weakened, expanded, or
        alternative expressions are rejected.

        Fail closed: any parse failure, unrecognized expression, or missing
        CHECK constraint raises RecoveryRequired.
        """
        check_expressions = self._extract_check_expressions(
            self._get_table_sql(conn, table))

        if not check_expressions:
            raise RecoveryRequired(
                "legacy %s missing CHECK constraint" % table)

        for condition in check_conditions:
            # Parse the expected condition: "column = value"
            cond_match = re.match(
                r'(\w+)\s*=\s*(\d+)',
                condition.replace(" ", ""))
            if not cond_match:
                # Cannot parse the expected condition - fail closed.
                raise RecoveryRequired(
                    "cannot parse expected CHECK condition: %s" % condition)
            col_name = cond_match.group(1)
            expected_value = cond_match.group(2)

            # Canonical patterns for the authorized constraint.
            canonical_col = col_name.lower()
            patterns = [
                r'^%s\s*=\s*%s$' % (canonical_col, expected_value),
                r'^%s\s*=\s*%s$' % (expected_value, canonical_col),
            ]

            # Every CHECK expression must match the canonical form.
            # If any CHECK expression is weakened or alternative, reject.
            for raw_expr in check_expressions:
                # Normalize: remove double quotes, lowercase, collapse whitespace.
                normalized = raw_expr.replace('"', '').lower()
                normalized = re.sub(r'\s+', ' ', normalized).strip()
                if not any(re.match(p, normalized) for p in patterns):
                    raise RecoveryRequired(
                        "legacy %s CHECK constraint is not the authorized "
                        "expression %s = %s: got %s"
                        % (table, col_name, expected_value, raw_expr.strip()))

    def _get_table_sql(self, conn, table):
        """Return the CREATE TABLE SQL for the given table from sqlite_master."""
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (table,)).fetchone()
        if row is None:
            raise RecoveryRequired(
                "legacy %s table definition missing" % table)
        return row[0] or ""

    def _extract_check_expressions(self, table_sql):
        """Extract CHECK constraint expressions from CREATE TABLE SQL.

        Uses a character-by-character SQL scanner that tracks state to
        distinguish actual CHECK constraints from CHECK-like text inside
        string literals, comments, or quoted identifiers.

        Returns a list of CHECK expression strings (the content inside
        the parentheses), or an empty list if no CHECK constraints found.
        Malformed or unbalanced parentheses cause the offending CHECK to
        be skipped (fail closed: if no valid CHECK remains, the caller
        raises RecoveryRequired for a missing constraint).

        Scanner states:
          NORMAL           - SQL code outside any quotes/comments
          SINGLE_QUOTE     - inside a single-quoted string literal
          DOUBLE_QUOTE     - inside a double-quoted identifier
          BACKTICK_QUOTE   - inside a backtick-quoted identifier
          BRACKET_QUOTE    - inside a bracket-quoted identifier
          BLOCK_COMMENT    - inside a /* ... */ comment
          LINE_COMMENT     - inside a -- ... comment
        """
        import re

        expressions = []
        i = 0
        n = len(table_sql)
        state = "NORMAL"

        while i < n:
            ch = table_sql[i]

            if state == "NORMAL":
                if ch == "'":
                    state = "SINGLE_QUOTE"
                    i += 1
                elif ch == '"':
                    state = "DOUBLE_QUOTE"
                    i += 1
                elif ch == "`":
                    state = "BACKTICK_QUOTE"
                    i += 1
                elif ch == "[":
                    state = "BRACKET_QUOTE"
                    i += 1
                elif ch == "/" and i + 1 < n and table_sql[i + 1] == "*":
                    state = "BLOCK_COMMENT"
                    i += 2
                elif ch == "-" and i + 1 < n and table_sql[i + 1] == "-":
                    state = "LINE_COMMENT"
                    i += 2
                elif ch.isalpha() or ch == "_":
                    word_start = i
                    while i < n and (table_sql[i].isalnum() or table_sql[i] == "_"):
                        i += 1
                    word = table_sql[word_start:i]
                    if word.upper() == "CHECK":
                        # Skip whitespace after CHECK keyword
                        while i < n and table_sql[i] in " \t\n\r":
                            i += 1
                        if i < n and table_sql[i] == "(":
                            # Extract balanced parenthesized expression
                            i += 1  # skip '('
                            depth = 1
                            expr_start = i
                            while i < n and depth > 0:
                                if table_sql[i] == "(":
                                    depth += 1
                                elif table_sql[i] == ")":
                                    depth -= 1
                                i += 1
                            if depth == 0:
                                expr = table_sql[expr_start:i - 1]
                                expressions.append(expr)
                            # If depth != 0, malformed parentheses: skip this CHECK
                    # else: some other keyword - continue scanning
                else:
                    i += 1

            elif state == "SINGLE_QUOTE":
                if ch == "'":
                    if i + 1 < n and table_sql[i + 1] == "'":
                        i += 2  # escaped quote
                    else:
                        state = "NORMAL"
                        i += 1
                else:
                    i += 1

            elif state == "DOUBLE_QUOTE":
                if ch == '"':
                    if i + 1 < n and table_sql[i + 1] == '"':
                        i += 2  # escaped quote
                    else:
                        state = "NORMAL"
                        i += 1
                else:
                    i += 1

            elif state == "BACKTICK_QUOTE":
                if ch == "`":
                    if i + 1 < n and table_sql[i + 1] == "`":
                        i += 2  # escaped backtick
                    else:
                        state = "NORMAL"
                        i += 1
                else:
                    i += 1

            elif state == "BRACKET_QUOTE":
                if ch == "]":
                    state = "NORMAL"
                    i += 1
                else:
                    i += 1

            elif state == "BLOCK_COMMENT":
                if ch == "*" and i + 1 < n and table_sql[i + 1] == "/":
                    state = "NORMAL"
                    i += 2
                else:
                    i += 1

            elif state == "LINE_COMMENT":
                if ch == "\n":
                    state = "NORMAL"
                i += 1

        return expressions

    def _get_unique_constraints(self, conn, table):
        """Return list of frozensets of column names for UNIQUE constraints.

        Uses PRAGMA index_list/index_info, filtering to indexes with
        origin='u' (created by a UNIQUE constraint) so that indexes created
        explicitly by CREATE UNIQUE INDEX are not confused with constraint
        indexes.
        """
        indexes = conn.execute("PRAGMA index_list(%s)" % table).fetchall()
        result = []
        for idx_row in indexes:
            idx_name = idx_row[1]
            is_unique = idx_row[2]
            origin = idx_row[3] if len(idx_row) > 3 else None
            if not is_unique or origin != 'u':
                continue
            cols = [row[2] for row in conn.execute(
                "PRAGMA index_info(%s)" % idx_name).fetchall()]
            result.append(frozenset(cols))
        return result

    def _migrate_clock_provenance(self) -> None:
        """Verify legacy integrity before adding clock provenance columns.

        The legacy database is verified against its checkpoint and external
        anchor BEFORE any schema mutation. If verification fails, no changes
        are made and RecoveryRequired is raised. Migration is idempotent:
        if provenance columns already exist, _verify_existing() validates
        current state.

        Crash safety: the SQLite schema change is committed first, while
        historical rows keep NULL provenance. The checkpoint sidecar and
        independent external anchor are updated only after the database
        transaction commits, so a crash leaves the database in a known,
        verifiable state (either still-legacy and re-verifiable, or
        migrated and fail-closed on digest mismatch).
        """
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            self._fault("before_legacy_verify")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()}
            has_provenance = {"clock_source_id", "clock_sample_id", "clock_uncertainty_ms"} <= columns

            if has_provenance:
                # Already migrated; _verify_existing() validates current state.
                conn.commit()
                return

            # --- Legacy store: verify schema and digest BEFORE any mutation ---
            # Schema recognition first: refuse ambiguous or partial schemas so a
            # missing column/table is reported as RecoveryRequired, not a raw
            # OperationalError from the digest query.
            self._verify_legacy_schema(conn)
            self._fault("after_legacy_verify")

            # Legacy digest uses exactly the 9 pre-provenance columns.
            legacy_digest = self._legacy_database_digest(conn)
            checkpoint = self._read_checkpoint()
            prior_anchor = self._anchor_snapshot()

            if not hmac.compare_digest(legacy_digest, checkpoint["database_sha256"]):
                conn.rollback()
                raise RecoveryRequired(
                    "legacy database digest does not match checkpoint")
            if not hmac.compare_digest(legacy_digest, prior_anchor.database_sha256):
                conn.rollback()
                raise RecoveryRequired(
                    "legacy database digest does not match external anchor")

            self._fault("before_schema_change")

            # Add provenance columns (NULL for historical rows - honestly never fabricated).
            if "clock_source_id" not in columns:
                conn.execute("ALTER TABLE records ADD COLUMN clock_source_id TEXT")
            if "clock_sample_id" not in columns:
                conn.execute("ALTER TABLE records ADD COLUMN clock_sample_id TEXT")
            if "clock_uncertainty_ms" not in columns:
                conn.execute("ALTER TABLE records ADD COLUMN clock_uncertainty_ms REAL")
            self._fault("after_schema_change_before_commit")

            # Commit the schema change while historical rows have NULL provenance.
            conn.commit()
            self._fault("after_db_commit_before_checkpoint")
        except Exception:
            if conn is not None and conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

        # --- Checkpoint and anchor are updated outside the DB transaction ---
        # They cannot be part of the same SQLite transaction. Commit the DB
        # first so a crash leaves the database in a known state; a subsequent
        # startup either resumes (still-legacy, re-verifiable) or fails closed
        # (migrated, digest mismatch).
        digest = self._database_digest()
        self._write_checkpoint(digest)
        self._fault("after_checkpoint_before_anchor")
        if not self._advance_anchor(prior_anchor, digest):
            raise RecoveryRequired(
                "external anchor refused clock-provenance migration")
        self._fault("after_anchor_before_complete")

    def high_watermark(self, stream_id):
        try:
            self._verify_existing()
            c = self._connect()
            try:
                row = c.execute("SELECT MAX(sequence) FROM records WHERE stream_id=?", (stream_id,)).fetchone()
                return row[0] or 0
            finally:
                c.close()
        except (RecoveryRequired, sqlite3.DatabaseError):
            return None

    def prior_state_for(self, envelope):
        """Read validated per-stream replay state after checkpoint consistency check."""
        sid = stream_identity(envelope)
        try:
            self._verify_existing()
            c = self._connect()
            try:
                rows = c.execute("SELECT sequence,evidence_id,capture_id,content_hash,capture_timestamp,broker_trade_date,validation_timestamp FROM records WHERE stream_id=? ORDER BY sequence", (sid,)).fetchall()
            finally:
                c.close()
            if not rows:
                return PriorStreamState(sid, 0, "", "")
            last = rows[-1]
            return PriorStreamState(sid, last[0], last[4], last[5],
                tuple(r[1] for r in rows), tuple(r[2] for r in rows), tuple(r[3] for r in rows), last[6])
        except (RecoveryRequired, sqlite3.DatabaseError) as exc:
            raise RecoveryRequired("replay state unavailable or inconsistent") from exc

    def recovery_state(self):
        from .enums import RecoveryState
        self._verify_existing()
        c = self._connect()
        try:
            row = c.execute("SELECT state FROM recovery_state WHERE singleton=1").fetchone()
            if row is None: raise RecoveryRequired("recovery state missing")
            return RecoveryState(row[0])
        except (ValueError, sqlite3.DatabaseError) as exc:
            raise RecoveryRequired("recovery state invalid") from exc
        finally:
            c.close()

    def transition_recovery(self, target, *, permit=None, authorization=None):
        """Persist state transitions under the same checkpoint generation as replay state."""
        from .recovery import RecoveryController
        from .enums import RecoveryState
        c = None
        try:
            c = self._connect(); c.execute("BEGIN IMMEDIATE")
            checkpoint = self._read_checkpoint()
            prior_anchor = self._anchor_snapshot()
            current_digest = self._database_digest(c)
            if not hmac.compare_digest(current_digest, checkpoint["database_sha256"]) or not hmac.compare_digest(current_digest, prior_anchor.database_sha256):
                c.rollback(); return FailureCode.RECOVERY_REQUIRED
            row = c.execute("SELECT state,generation,proof_sha256,proof_highwater,transition_id FROM recovery_state WHERE singleton=1").fetchone()
            if row is None:
                c.rollback(); return FailureCode.RECOVERY_REQUIRED
            try: current = RecoveryState(row[0])
            except ValueError:
                c.rollback(); return FailureCode.RECOVERY_REQUIRED
            controller = RecoveryController(current)
            max_row = c.execute("SELECT COALESCE(MAX(sequence),0) FROM records").fetchone()
            nonce_used = False
            if target in (RecoveryState.RECOVERY_VERIFIED, RecoveryState.READY):
                from .recovery import RecoveryPermit
                if not isinstance(permit, RecoveryPermit) or not all(hasattr(permit, name) for name in ("nonce", "permit_id", "recovery_session_id", "database_sha256", "high_watermark", "evidence_reference")):
                    c.rollback(); return FailureCode.RECOVERY_SIGNATURE_MISSING
                nonce_used = c.execute("SELECT 1 FROM recovery_nonces WHERE nonce=? OR permit_id=?", (permit.nonce, permit.permit_id)).fetchone() is not None
                failure = controller.transition(target, permit=permit, authorization=authorization,
                    nonce_used=nonce_used, expected_database_sha256=current_digest,
                    expected_high_watermark=max_row[0])
            else:
                failure = controller.transition(target)
            if failure is not None:
                c.rollback(); return failure
            proof_sha, proof_highwater, transition_id = row[2], row[3], row[4]
            if target == RecoveryState.RECOVERY_VERIFIED:
                c.execute("INSERT INTO recovery_nonces VALUES(?,?,?)", (permit.nonce, permit.permit_id, permit.recovery_session_id))
                proof_sha, proof_highwater, transition_id = permit.database_sha256, permit.high_watermark, permit.evidence_reference
            elif target == RecoveryState.READY and current == RecoveryState.RECOVERY_VERIFIED:
                c.execute("INSERT INTO recovery_nonces VALUES(?,?,?)", (permit.nonce, permit.permit_id, permit.recovery_session_id))
                if not proof_sha or proof_highwater < 0 or not transition_id or permit.evidence_reference != transition_id:
                    c.rollback(); return FailureCode.RECOVERY_SCOPE_MISMATCH
                proof_sha, proof_highwater, transition_id = None, 0, None
            c.execute("UPDATE recovery_state SET state=?,generation=?,proof_sha256=?,proof_highwater=?,transition_id=? WHERE singleton=1",
                (controller.state.value, row[1] + 1, proof_sha, proof_highwater, transition_id))
            self._fault("before_recovery_commit")
            c.commit()
            self._fault("after_recovery_commit")
            new_digest = self._database_digest()
            self._write_checkpoint(new_digest)
            self._fault("after_recovery_checkpoint")
            if not self._advance_anchor(prior_anchor, new_digest):
                return FailureCode.RECOVERY_REQUIRED
            self._fault("after_recovery_anchor")
            return None
        except (sqlite3.DatabaseError, OSError, RuntimeError, RecoveryRequired):
            if c is not None and c.in_transaction: c.rollback()
            return FailureCode.PERSISTENCE_FAILURE
        finally:
            if c is not None: c.close()
