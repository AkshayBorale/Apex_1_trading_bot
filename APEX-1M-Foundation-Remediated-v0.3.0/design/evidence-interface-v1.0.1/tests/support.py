"""Ephemeral synthetic envelope and key builders. No credentials or broker keys are stored."""
import base64
import copy
import hashlib
import hmac
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from evidence_interface.canonicalization import canonical_json
from evidence_interface.enums import EvidenceClass
from evidence_interface.hashing import content_digest, signed_material
from evidence_interface.models import CollectorRecord, ExpectedIdentity, TrustMaterial, TrustedKey
from evidence_interface.anchor import AnchorState
from evidence_interface.policy import PolicyRegistry, make_policy, reference_policy
from evidence_interface.models import PriorStreamState
from evidence_interface import clock as trusted_clock_module
from evidence_interface.clock import ClockSample
from evidence_interface.replay import RecoveryRequired

NOW_TEXT = "2026-01-05T12:00:00.000000Z"
START_TEXT = "2026-01-05T11:59:00.000000Z"
END_TEXT = NOW_TEXT
NOW = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
BROKER_DATE = date(2026, 1, 5)


class TestClockAuthority:
    """Synthetic clock used only by the isolated test suite."""
    def __init__(self, value=NOW):
        self._wall = value
        self._monotonic = 0
        self.sample_calls = 0
        import threading
        self._lock = threading.Lock()

    def set(self, value):
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("test clock requires timezone-aware datetime")
        self._wall = value.astimezone(timezone.utc)

    def sample(self):
        import hashlib
        with self._lock:
            self.sample_calls += 1
            self._monotonic += 1_000_000_000
            wall_ns = int(self._wall.timestamp() * 1_000_000_000)
            sample_id = hashlib.sha256(
                ("SYNTHETIC_TEST_CLOCK|" + str(wall_ns) + "|" + str(self._monotonic)).encode("ascii")
            ).hexdigest()
            return ClockSample(self._wall, self._monotonic, "SYNTHETIC_TEST_CLOCK", 0.0, sample_id, True)


def set_test_clock(value):
    authority = trusted_clock_module._CLOCK_AUTHORITY
    if not isinstance(authority, TestClockAuthority):
        raise AssertionError("synthetic test clock fixture is not installed")
    authority.set(value)


def base_payload(kind):
    if kind == "account_snapshot": return {"balance": "1000.00", "equity": "1000.00", "currency": "USD"}
    if kind == "position_snapshot": return {"positions": [{"record_id": "position-1", "symbol_id": "EURUSD", "direction": "BUY", "volume": "0.10", "floating_pnl": "1.25", "currency": "USD"}]}
    if kind == "deal_history": return {"deals": [{"record_id": "deal-1", "order_id": "order-1", "position_id": "position-1", "symbol_id": "EURUSD", "direction": "BUY", "volume": "0.10", "gross": "1.50", "costs": [{"component_id": "cost-1", "category": "commission", "amount": "0.25", "currency": "USD"}], "currency": "USD", "source_timestamp": END_TEXT}]}
    if kind == "market_tick": return {"bid": "1.10000", "ask": "1.10010", "last": "1.10005", "quote_currency": "USD"}
    if kind == "completed_m1_bar": return {"open": "1.10000", "high": "1.10100", "low": "1.09900", "close": "1.10050", "volume": "25", "open_timestamp": START_TEXT, "close_timestamp": END_TEXT, "complete": True}
    if kind == "symbol_properties": return {"contract_size": "100000", "tick_size": "0.00001", "tick_value": "1", "profit_currency": "USD", "volume_min": "0.01", "volume_max": "100", "volume_step": "0.01"}
    if kind == "fx_conversion": return {"base_currency": "EUR", "quote_currency": "USD", "rate": "1.10000", "side": "BID"}
    raise ValueError(kind)


def create_test_keys():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from secrets import token_bytes
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    hmac_key = token_bytes(32)
    signature = TrustedKey("synthetic-ed25519-1", "Ed25519", public, "SYNTHETIC_TEST_ONLY", "ACTIVE", "2026-01-01T00:00:00.000000Z", "2027-01-01T00:00:00.000000Z", "BrokerSynthetic")
    local = TrustedKey("synthetic-hmac-1", "HMAC-SHA256", hmac_key, "SYNTHETIC_TEST_ONLY", "ACTIVE", "2026-01-01T00:00:00.000000Z", "2027-01-01T00:00:00.000000Z", "LocalSynthetic")
    collector = CollectorRecord("collector-synthetic", "1.0.0", "a" * 64, "SYNTHETIC_TEST_ONLY", "ACTIVE")
    return private, hmac_key, TrustMaterial((signature,), (local,), (collector,))


def make_mapping(kind="account_snapshot", evidence_class=EvidenceClass.B_TRUSTED_LOCAL, *, sequence=1, capture_id=None, payload=None):
    record_payload = copy.deepcopy(payload if payload is not None else base_payload(kind))
    if kind == "position_snapshot": ids = [x["record_id"] for x in record_payload["positions"]]
    elif kind == "deal_history": ids = [x["record_id"] for x in record_payload["deals"]]
    else: ids = ["record-1"]
    pages = [{"page_id": "page-1", "sequence": 1, "cursor_in": "START", "cursor_out": "END", "record_count": len(ids), "record_ids": ids, "covered_start": START_TEXT, "covered_end": END_TEXT}]
    pages[0]["content_hash"] = hashlib.sha256(canonical_json(pages[0])).hexdigest()
    completion = {"expected_page_count": 1, "received_page_count": 1, "page_ids": ["page-1"], "page_sequences": [1], "cursors": ["START", "END"], "completion_marker": "QUERY_COMPLETE_V1", "capture_id": capture_id or "capture-1", "record_count": len(ids), "record_ids": ids, "query_window_start": START_TEXT, "query_window_end": END_TEXT, "pages": pages}
    symbol = kind in ("market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion")
    return {"schema_version": "1.0", "evidence_id": "evidence-%s-%s" % (kind, sequence), "evidence_class": evidence_class.value, "evidence_type": kind, "source_id": "source-synthetic", "collector_id": "collector-synthetic" if evidence_class == EvidenceClass.B_TRUSTED_LOCAL else None, "collector_version": "1.0.0" if evidence_class == EvidenceClass.B_TRUSTED_LOCAL else None, "account_id": "account-1", "broker_id": "BrokerSynthetic", "server_id": "server-1", "symbol_id": "EURUSD" if symbol else None, "capture_id": capture_id or "capture-1", "capture_timestamp": NOW_TEXT, "source_timestamp": NOW_TEXT, "broker_trade_date": "2026-01-05", "sequence_number": sequence, "high_watermark": sequence, "surface_id": kind, "query_id": "query-1", "query_window_start": START_TEXT, "query_window_end": END_TEXT, "pagination_metadata": {"expected_page_count": 1, "received_page_count": 1, "first_cursor": "START", "final_cursor": "END"}, "completion_metadata": completion, "record_count": len(ids), "record_ids": ids, "payload": record_payload, "content_hash": "0" * 64, "hash_algorithm": "SHA-256", "signature_metadata": None, "hmac_metadata": None, "parent_evidence_ids": [], "validation_context": {"purpose": "SYNTHETIC_TEST_ONLY"}, "schema_status": "UNVALIDATED"}


def seal(mapping, *, signing_private=None, hmac_key=None):
    obj = copy.deepcopy(mapping)
    obj["signature_metadata"] = None; obj["hmac_metadata"] = None
    obj["content_hash"] = content_digest(obj)
    if obj["evidence_class"] == EvidenceClass.A_BROKER_CRYPTOGRAPHIC.value:
        if signing_private is None: raise ValueError("ephemeral synthetic signer required")
        signature = signing_private.sign(signed_material(obj))
        obj["signature_metadata"] = {"algorithm": "Ed25519", "key_id": "synthetic-ed25519-1", "signature_b64": base64.b64encode(signature).decode("ascii"), "issuer_id": obj["broker_id"]}
    if obj["evidence_class"] == EvidenceClass.C_LOCAL_HMAC.value:
        if hmac_key is None: raise ValueError("ephemeral synthetic HMAC key required")
        mac = hmac.new(hmac_key, signed_material(obj), hashlib.sha256).hexdigest()
        obj["hmac_metadata"] = {"algorithm": "HMAC-SHA256", "key_id": "synthetic-hmac-1", "mac_hex": mac}
    return canonical_json(obj)


def expected(kind="account_snapshot", *, account="account-1", broker="BrokerSynthetic", server="server-1", symbol=None, collector="collector-synthetic", capture="capture-1", broker_date=BROKER_DATE):
    if symbol is None and kind in ("market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion"): symbol = "EURUSD"
    return ExpectedIdentity(broker, server, account, collector, symbol, kind, capture, broker_date)


def initial_prior(kind="account_snapshot", *, broker="BrokerSynthetic", server="server-1", account="account-1", collector="collector-synthetic", symbol=None):
    if symbol is None and kind in ("market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion"): symbol = "EURUSD"
    stream = "|".join((broker, server, account, collector or "-", symbol or "-", kind))
    return PriorStreamState(stream, 0, "", "")


def recovery_signer():
    """Ephemeral synthetic signer and trust registry, never a production key."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from evidence_interface.recovery import RecoveryTrustConfiguration, TrustedRecoveryKey
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    key = TrustedRecoveryKey("reviewer-synthetic", "synthetic-recovery-key", public, "Ed25519",
        "2026-01-01T00:00:00.000000Z", "2027-01-01T00:00:00.000000Z")
    return private, RecoveryTrustConfiguration((key,))


def signed_recovery_permit(store, private, *, target_state, nonce, permit_id, evidence_reference="proof-1",
                           scope="synthetic-scope-1", session="session-1", issuer="reviewer-synthetic",
                           key_id="synthetic-recovery-key", issued_at="2026-01-05T11:59:00.000000Z",
                           not_before="2026-01-05T11:59:00.000000Z", expires_at="2026-01-05T12:05:00.000000Z",
                           database_sha256=None, high_watermark=None, signature=None):
    import base64
    from dataclasses import replace
    from evidence_interface.recovery import RecoveryPermit, canonical_permit_bytes
    digest = store._database_digest() if database_sha256 is None else database_sha256
    if high_watermark is None:
        c=store._connect()
        try: high_watermark=c.execute("SELECT COALESCE(MAX(sequence),0) FROM records").fetchone()[0]
        finally: c.close()
    permit = RecoveryPermit(permit_id, "1", issuer, key_id, target_state.value, scope, session,
        evidence_reference, issued_at, not_before, expires_at, nonce, "Ed25519", "",
        digest, high_watermark)
    sig = private.sign(canonical_permit_bytes(permit)) if signature is None else signature
    return replace(permit, signature=base64.b64encode(sig).decode("ascii"))


def recovery_context(trust, *, session="session-1", scope="synthetic-scope-1", evidence_reference="proof-1",
                     issuer="reviewer-synthetic", key_id="synthetic-recovery-key", now=NOW):
    from evidence_interface.recovery import RecoveryAuthorizationContext
    set_test_clock(now)
    return RecoveryAuthorizationContext(issuer, key_id, scope, session, evidence_reference, trust)


def synthetic_ready(store):
    """Test-only signed transitions with per-transition nonces."""
    from evidence_interface.enums import RecoveryState
    private, trust = recovery_signer()
    for target in (RecoveryState.RECOVERY_REQUIRED, RecoveryState.RECOVERY_IN_PROGRESS):
        if store.transition_recovery(target) is not None:
            raise AssertionError("synthetic recovery setup failed")
    for i, target in enumerate((RecoveryState.RECOVERY_VERIFIED, RecoveryState.READY), 1):
        permit = signed_recovery_permit(store, private, target_state=target, nonce="nonce-bootstrap-%d" % i,
            permit_id="permit-bootstrap-%d" % i)
        auth = recovery_context(trust)
        if store.transition_recovery(target, permit=permit, authorization=auth) is not None:
            raise AssertionError("synthetic recovery setup failed")
    return store


class MemoryAnchor:
    """Synthetic-only external monotonic anchor kept outside the replay files."""
    def __init__(self):
        from threading import Lock
        self._state = None; self._lock = Lock()
    def read(self):
        with self._lock: return self._state
    def initialize(self, digest):
        with self._lock:
            if self._state is not None: return False
            self._state = AnchorState(0, digest); return True
    def advance(self, expected_generation, expected_sha256, new_sha256):
        with self._lock:
            if self._state is None or self._state.generation != expected_generation or self._state.database_sha256 != expected_sha256: return False
            self._state = AnchorState(expected_generation + 1, new_sha256); return True


class AnchorDurabilityError(RecoveryRequired):
    """Raised when an anchor file was replaced but directory durability
    could not be confirmed. The file is visible at its path but may not
    survive a power loss because the directory entry update was not fsynced.

    Fail closed: do not report successful durability when the directory
    fsync failed. The caller must treat the anchor state as uncertain.
    """
    def __init__(self, message, path=None, operation=None):
        super().__init__(message)
        self.path = path
        self.operation = operation


class FileBackedAnchor:
    """File-backed persistent external monotonic anchor.

    Survives process termination and restart, which in-memory anchors cannot.
    All state transitions are compare-and-swap; the anchor is never blindly
    reset or rewritten. Used by the F-03 crash-restart tests.
    """
    def __init__(self, path):
        from threading import RLock
        self._path = Path(path)
        # Reentrant lock: advance() reads the current state (via read()) while
        # already holding the lock, so a plain Lock would self-deadlock.
        self._lock = RLock()

    def read(self):
        with self._lock:
            if not self._path.exists():
                return None
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                return None
            return AnchorState(int(data["generation"]), str(data["database_sha256"]))

    def initialize(self, digest):
        with self._lock:
            if self._path.exists():
                return False
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".pending")
            with tmp.open("w", encoding="utf-8") as f:
                f.write(json.dumps({"generation": 0, "database_sha256": digest},
                                   sort_keys=True, separators=(",", ":")) + "\n")
                f.flush(); os.fsync(f.fileno())
            os.replace(str(tmp), str(self._path))
            self._fsync_parent_directory()
            return True

    def advance(self, expected_generation, expected_sha256, new_sha256):
        with self._lock:
            data = self.read()
            if data is None:
                return False
            if data.generation != expected_generation or data.database_sha256 != expected_sha256:
                return False
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".pending")
            with tmp.open("w", encoding="utf-8") as f:
                f.write(json.dumps({"generation": expected_generation + 1,
                                    "database_sha256": new_sha256},
                                   sort_keys=True, separators=(",", ":")) + "\n")
                f.flush(); os.fsync(f.fileno())
            os.replace(str(tmp), str(self._path))
            self._fsync_parent_directory()
            return True

    def _fsync_parent_directory(self):
        """fsync the parent directory after atomic replacement so the rename is durable.

        Follows the same pattern used by the production checkpoint writer in
        evidence_interface/replay.py (_write_checkpoint).

        Raises:
            AnchorDurabilityError: if the directory fsync fails after the
                atomic os.replace() has already occurred. The file is visible
                but its durability is unconfirmed. Fail closed: do not report
                successful durability.
        """
        try:
            fd = os.open(str(self._path.parent), os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError as exc:
            # The atomic os.replace() already completed and the file content
            # is durable via the preceding file fsync. However, the directory
            # entry update may not survive a power loss. Fail closed: do not
            # report successful durability when directory fsync failed.
            raise AnchorDurabilityError(
                "directory fsync failed after anchor replacement; "
                "durability unconfirmed",
                path=str(self._path), operation="directory_fsync") from exc


def registry(*, allow_synthetic_a=False, ages=None, broker_origin_required=False):
    p = reference_policy()
    ages = dict(p.max_age_seconds_by_surface) if ages is None else ages
    p = make_policy(version=p.version, max_envelope_bytes=p.max_envelope_bytes, max_record_count=p.max_record_count, max_page_count=p.max_page_count, max_string_length=p.max_string_length, max_nesting_depth=p.max_nesting_depth, max_age_seconds_by_surface=ages, future_skew_seconds=p.future_skew_seconds, max_cross_surface_skew_seconds=p.max_cross_surface_skew_seconds, allow_sequence_gaps=False, accepted_schema_versions=p.accepted_schema_versions, broker_origin_required=broker_origin_required, allow_synthetic_class_a_verification=allow_synthetic_a)
    return PolicyRegistry((p,))
