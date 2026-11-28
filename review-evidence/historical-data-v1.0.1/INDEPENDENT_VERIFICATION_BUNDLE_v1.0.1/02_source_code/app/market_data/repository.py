"""Caller-owned SQLite persistence for Market Data metadata and quality events."""
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .models import DataQuality, SymbolMetadata
from .validation import canonical_timestamp, parse_canonical_timestamp


SERIALIZATION_SCHEMA_VERSION = 1
_DECIMAL_FIELDS = ("contract_size", "tick_size", "tick_value", "volume_min", "volume_max", "volume_step")
_STRING_FIELDS = (
    "broker_symbol", "canonical_symbol", "base_currency", "quote_currency", "profit_currency",
    "calculation_mode", "trading_status", "source", "version",
)
_REQUIRED_FIELDS = set(_STRING_FIELDS) | set(_DECIMAL_FIELDS) | {
    "digits", "effective_timestamp", "account_currency",
}


@dataclass(frozen=True)
class MetadataLoadResult:
    metadata: SymbolMetadata = None
    failure: str = None
    legacy: bool = False

    @property
    def ok(self):
        return self.metadata is not None and self.failure is None


@dataclass(frozen=True)
class MetadataHistoryLoadResult:
    metadata: tuple = ()
    failure: str = None
    legacy: bool = False

    @property
    def ok(self):
        return bool(self.metadata) and self.failure is None

    @property
    def versions(self):
        return self.metadata

    @property
    def effective_intervals(self):
        return tuple(
            (item, parse_canonical_timestamp(canonical_timestamp(item.effective_timestamp)),
             parse_canonical_timestamp(canonical_timestamp(self.metadata[index + 1].effective_timestamp))
             if index + 1 < len(self.metadata) else None)
            for index, item in enumerate(self.metadata)
        )


def serialize_symbol_metadata(metadata):
    if not isinstance(metadata, SymbolMetadata):
        raise ValueError("SymbolMetadata required")
    payload = {"schema_version": SERIALIZATION_SCHEMA_VERSION}
    for name in _STRING_FIELDS:
        payload[name] = getattr(metadata, name)
    for name in _DECIMAL_FIELDS:
        value = getattr(metadata, name)
        payload[name] = None if value is None else str(value)
    payload["digits"] = metadata.digits
    payload["account_currency"] = metadata.account_currency
    payload["effective_timestamp"] = canonical_timestamp(metadata.effective_timestamp)
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def deserialize_symbol_metadata(payload):
    try:
        data = json.loads(payload) if isinstance(payload, str) else dict(payload)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("MALFORMED_METADATA_PAYLOAD") from exc
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data.get("schema_version") != SERIALIZATION_SCHEMA_VERSION:
        raise ValueError("UNSUPPORTED_METADATA_SCHEMA")
    missing = _REQUIRED_FIELDS - set(data)
    if missing:
        raise ValueError("MISSING_METADATA_FIELDS:" + ",".join(sorted(missing)))
    try:
        decimals = {}
        for name in _DECIMAL_FIELDS:
            value = data[name]
            if value is None and name in ("contract_size", "tick_value"):
                decimals[name] = None
            elif type(value) is str:
                decimals[name] = Decimal(value)
            else:
                raise ValueError("NON_STRING_DECIMAL:" + name)
        if type(data["digits"]) is not int:
            raise ValueError("INVALID_DIGITS")
        timestamp = parse_canonical_timestamp(data["effective_timestamp"])
        values = {name: data[name] for name in _STRING_FIELDS}
        return SymbolMetadata(
            broker_symbol=values["broker_symbol"], canonical_symbol=values["canonical_symbol"],
            base_currency=values["base_currency"], quote_currency=values["quote_currency"],
            profit_currency=values["profit_currency"], contract_size=decimals["contract_size"],
            tick_size=decimals["tick_size"], tick_value=decimals["tick_value"], digits=data["digits"],
            volume_min=decimals["volume_min"], volume_max=decimals["volume_max"],
            volume_step=decimals["volume_step"], calculation_mode=values["calculation_mode"],
            trading_status=values["trading_status"], source=values["source"],
            effective_timestamp=timestamp, account_currency=data["account_currency"],
            version=values["version"],
        )
    except (InvalidOperation, TypeError, ValueError, KeyError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(("MISSING_", "INVALID_", "NON_STRING_")):
            raise
        raise ValueError("INVALID_METADATA_PAYLOAD") from exc


class MarketDataRepository:
    """Repository using the caller's connection; it never commits or rolls back."""

    def __init__(self, conn):
        self.conn = conn
        # Keep the original latest-only table readable for v1.0.1 clients. The
        # versioned table retains every complete specification for replay.
        self.conn.execute("CREATE TABLE IF NOT EXISTS market_symbol_metadata (canonical_symbol TEXT PRIMARY KEY, version TEXT NOT NULL, effective_ts TEXT NOT NULL, payload TEXT NOT NULL)")
        self.conn.execute("CREATE TABLE IF NOT EXISTS market_symbol_metadata_versions (canonical_symbol TEXT NOT NULL, version TEXT NOT NULL, schema_version INTEGER NOT NULL, effective_ts TEXT NOT NULL, payload TEXT NOT NULL, broker_symbol TEXT, PRIMARY KEY(canonical_symbol, version))")
        self.conn.execute("CREATE TABLE IF NOT EXISTS market_data_quality_events (id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, observed_ts TEXT NOT NULL, state TEXT NOT NULL, reasons TEXT NOT NULL)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_market_quality_symbol_ts ON market_data_quality_events(symbol, observed_ts)")
        self._migrate_history_index()

    def _migrate_history_index(self):
        """Versioned, caller-transaction-owned migration for the v2 history lookup index."""
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS market_data_schema_version "
            "(component TEXT PRIMARY KEY, version INTEGER NOT NULL)"
        )
        row = self.conn.execute(
            "SELECT version FROM market_data_schema_version WHERE component='market_data_repository'"
        ).fetchone()
        current = 1 if row is None else int(row[0])
        columns = {item[1] for item in self.conn.execute("PRAGMA table_info(market_symbol_metadata_versions)").fetchall()}
        if "broker_symbol" not in columns:
            self.conn.execute("ALTER TABLE market_symbol_metadata_versions ADD COLUMN broker_symbol TEXT")
        if current < 2:
            rows = self.conn.execute(
                "SELECT canonical_symbol, version, payload FROM market_symbol_metadata_versions WHERE broker_symbol IS NULL"
            ).fetchall()
            for item in rows:
                canonical = item[0]
                try:
                    payload = json.loads(item[2])
                    broker_symbol = payload.get("broker_symbol") if isinstance(payload, dict) else None
                except (TypeError, ValueError):
                    broker_symbol = None
                if isinstance(broker_symbol, str) and broker_symbol:
                    self.conn.execute(
                        "UPDATE market_symbol_metadata_versions SET broker_symbol=? WHERE canonical_symbol=? AND version=?",
                        (broker_symbol, canonical, item[1]),
                    )
            self.conn.execute(
                "INSERT INTO market_data_schema_version(component,version) VALUES('market_data_repository',2) "
                "ON CONFLICT(component) DO UPDATE SET version=excluded.version"
            )

    def save_metadata(self, metadata):
        payload = serialize_symbol_metadata(metadata)
        effective = canonical_timestamp(metadata.effective_timestamp)
        existing = self.conn.execute(
            "SELECT payload FROM market_symbol_metadata_versions WHERE canonical_symbol=? AND version=?",
            (metadata.canonical_symbol, metadata.version),
        ).fetchone()
        if existing is not None:
            existing_payload = existing[0]
            try:
                prior = deserialize_symbol_metadata(existing_payload)
            except ValueError as exc:
                raise ValueError("CORRUPTED_METADATA_VERSION_CANNOT_BE_REPLACED") from exc
            if prior != metadata:
                raise ValueError("METADATA_VERSION_CONFLICT")
        conflicting = self.conn.execute(
            "SELECT version FROM market_symbol_metadata_versions WHERE canonical_symbol=? AND effective_ts=? AND version<>?",
            (metadata.canonical_symbol, effective, metadata.version),
        ).fetchone()
        if conflicting is not None:
            raise ValueError("METADATA_EFFECTIVE_TIME_CONFLICT")
        self.conn.execute(
            "INSERT OR REPLACE INTO market_symbol_metadata_versions(canonical_symbol,version,schema_version,effective_ts,payload,broker_symbol) VALUES(?,?,?,?,?,?)",
            (metadata.canonical_symbol, metadata.version, SERIALIZATION_SCHEMA_VERSION, effective, payload, metadata.broker_symbol),
        )
        self.conn.execute(
            "INSERT OR REPLACE INTO market_symbol_metadata(canonical_symbol,version,effective_ts,payload) VALUES(?,?,?,?)",
            (metadata.canonical_symbol, metadata.version, effective, payload),
        )

    def load_metadata_versions(self, broker_symbol):
        """Load and validate the complete effective-time history, or fail without partial results."""
        if type(broker_symbol) is not str or not broker_symbol or broker_symbol.strip() != broker_symbol:
            return MetadataHistoryLoadResult(failure="INVALID_BROKER_SYMBOL")
        rows = self.conn.execute(
            "SELECT canonical_symbol,version,schema_version,effective_ts,payload,broker_symbol "
            "FROM market_symbol_metadata_versions ORDER BY effective_ts ASC,version ASC"
        ).fetchall()
        found = []
        for row in rows:
            canonical, row_version, schema_version, effective, payload, indexed_broker = row
            try:
                header = json.loads(payload)
                header_broker = header.get("broker_symbol") if isinstance(header, dict) else None
            except (TypeError, ValueError):
                header = None
                header_broker = None
            matches = indexed_broker == broker_symbol or canonical == broker_symbol or header_broker == broker_symbol
            if not matches:
                if indexed_broker is None and header is None:
                    return MetadataHistoryLoadResult(failure="UNIDENTIFIABLE_CORRUPT_METADATA_RECORD")
                continue
            try:
                metadata = deserialize_symbol_metadata(payload)
                if type(schema_version) is not int or schema_version != SERIALIZATION_SCHEMA_VERSION:
                    raise ValueError("UNSUPPORTED_METADATA_SCHEMA")
                if metadata.canonical_symbol != canonical:
                    raise ValueError("METADATA_CANONICAL_INDEX_MISMATCH")
                if metadata.version != row_version:
                    raise ValueError("METADATA_VERSION_INDEX_MISMATCH")
                if canonical_timestamp(metadata.effective_timestamp) != effective:
                    raise ValueError("METADATA_EFFECTIVE_TIME_INDEX_MISMATCH")
                if indexed_broker is not None and metadata.broker_symbol != indexed_broker:
                    raise ValueError("METADATA_BROKER_INDEX_MISMATCH")
                if metadata.broker_symbol != broker_symbol and metadata.canonical_symbol != broker_symbol:
                    raise ValueError("METADATA_BROKER_SYMBOL_MISMATCH")
            except (TypeError, ValueError, KeyError) as exc:
                return MetadataHistoryLoadResult(failure=f"CORRUPTED_METADATA_HISTORY:{row_version}:{exc}")
            found.append(metadata)
        if not found:
            return MetadataHistoryLoadResult(failure="METADATA_HISTORY_NOT_FOUND")
        if len({item.version for item in found}) != len(found):
            return MetadataHistoryLoadResult(failure="DUPLICATE_METADATA_VERSION")
        if len({item.canonical_symbol for item in found}) != 1:
            return MetadataHistoryLoadResult(failure="METADATA_CANONICAL_SYMBOL_CONFLICT")
        timestamps = [canonical_timestamp(item.effective_timestamp) for item in found]
        if len(set(timestamps)) != len(timestamps):
            return MetadataHistoryLoadResult(failure="METADATA_EFFECTIVE_TIME_CONFLICT")
        found.sort(key=lambda item: (canonical_timestamp(item.effective_timestamp), item.version))
        # Effective periods are half-open [this version's start, next version's start).
        # Unique, strictly increasing starts therefore cannot overlap.
        return MetadataHistoryLoadResult(metadata=tuple(found))

    def load_metadata(self, broker_symbol, version=None):
        if not isinstance(broker_symbol, str) or not broker_symbol:
            return MetadataLoadResult(failure="INVALID_BROKER_SYMBOL")
        rows = self.conn.execute(
            "SELECT canonical_symbol,version,payload FROM market_symbol_metadata_versions ORDER BY effective_ts DESC, version DESC"
        ).fetchall()
        for row in rows:
            canonical = row["canonical_symbol"] if hasattr(row, "keys") else row[0]
            row_version = row["version"] if hasattr(row, "keys") else row[1]
            payload = row["payload"] if hasattr(row, "keys") else row[2]
            if version is not None and row_version != version:
                continue
            if canonical != broker_symbol:
                try:
                    header = json.loads(payload)
                except (TypeError, ValueError):
                    continue
                if header.get("broker_symbol") != broker_symbol:
                    continue
            try:
                metadata = deserialize_symbol_metadata(payload)
            except ValueError as exc:
                return MetadataLoadResult(failure=str(exc))
            if metadata.broker_symbol == broker_symbol or metadata.canonical_symbol == broker_symbol:
                return MetadataLoadResult(metadata=metadata)

        legacy_rows = self.conn.execute(
            "SELECT canonical_symbol,version,payload FROM market_symbol_metadata ORDER BY effective_ts DESC"
        ).fetchall()
        for legacy in legacy_rows:
            canonical = legacy["canonical_symbol"] if hasattr(legacy, "keys") else legacy[0]
            row_version = legacy["version"] if hasattr(legacy, "keys") else legacy[1]
            payload = legacy["payload"] if hasattr(legacy, "keys") else legacy[2]
            if version is not None and row_version != version:
                continue
            try:
                data = json.loads(payload)
            except (TypeError, ValueError):
                if canonical == broker_symbol:
                    return MetadataLoadResult(failure="MALFORMED_LEGACY_METADATA", legacy=True)
                continue
            if canonical != broker_symbol and data.get("broker_symbol") != broker_symbol:
                continue
            if data.get("schema_version") == SERIALIZATION_SCHEMA_VERSION:
                try:
                    return MetadataLoadResult(metadata=deserialize_symbol_metadata(payload))
                except ValueError as exc:
                    return MetadataLoadResult(failure=str(exc), legacy=True)
            return MetadataLoadResult(failure="LEGACY_INCOMPLETE_METADATA", legacy=True)
        return MetadataLoadResult(failure="METADATA_NOT_FOUND")

    def save_quality(self, quality, observed_at):
        if not isinstance(quality, DataQuality):
            raise ValueError("DataQuality required")
        self.conn.execute(
            "INSERT INTO market_data_quality_events(symbol,observed_ts,state,reasons) VALUES(?,?,?,?)",
            (quality.symbol, canonical_timestamp(observed_at), quality.state.value, json.dumps(quality.reasons)),
        )
