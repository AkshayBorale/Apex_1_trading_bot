"""SQLite replay ledger with explicit bootstrap, CAS sequence and fail-closed checkpoint."""
import hashlib
import hmac
import json
import os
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
        except OSError:
            # Directory fsync is not portable; a subsequent mismatch remains fail-closed.
            pass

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
        A table is not treated as a valid legacy store merely because the
        provenance columns are absent.
        """
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        required = {"records", "recovery_state", "recovery_nonces"}
        if not required <= tables:
            raise RecoveryRequired("legacy schema missing required tables")

        columns = {row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()}
        legacy_columns = {
            "stream_id", "sequence", "evidence_id", "capture_id",
            "content_hash", "payload_sha256", "capture_timestamp",
            "broker_trade_date", "validation_timestamp",
        }
        if columns != legacy_columns:
            raise RecoveryRequired(
                "unrecognized records schema; refusing to migrate")

        row = conn.execute(
            "SELECT state FROM recovery_state WHERE singleton=1").fetchone()
        if row is None:
            raise RecoveryRequired("recovery state missing")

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
