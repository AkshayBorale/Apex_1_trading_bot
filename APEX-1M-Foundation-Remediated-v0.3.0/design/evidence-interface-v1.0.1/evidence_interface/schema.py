"""Version 1 wire schema, strict identifiers and immutable envelope parsing."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from .canonicalization import CanonicalizationError, canonical_json, parse_json, parse_timestamp
from .enums import EvidenceClass, Surface
from .hashing import content_digest
from .identity import valid_identifier
from .models import EvidenceEnvelope

FIELDS = {
    "schema_version", "evidence_id", "evidence_class", "evidence_type", "source_id",
    "collector_id", "collector_version", "account_id", "broker_id", "server_id", "symbol_id",
    "capture_id", "capture_timestamp", "source_timestamp", "broker_trade_date", "sequence_number",
    "high_watermark", "surface_id", "query_id", "query_window_start", "query_window_end",
    "pagination_metadata", "completion_metadata", "record_count", "record_ids", "payload",
    "content_hash", "hash_algorithm", "signature_metadata", "hmac_metadata",
    "parent_evidence_ids", "validation_context", "schema_status",
}
DECIMAL = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")
SYNTHETIC_VOLUME_MAX = Decimal("1000000")
SYNTHETIC_VOLUME_MAX_SCALE = 8
HASH = re.compile(r"^[0-9a-f]{64}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TYPES = {s.value for s in Surface}
PAYLOAD_FIELDS = {
    "account_snapshot": {"balance", "equity", "currency"},
    "position_snapshot": {"positions"},
    "deal_history": {"deals"},
    "market_tick": {"bid", "ask", "last", "quote_currency"},
    "completed_m1_bar": {"open", "high", "low", "close", "volume", "open_timestamp", "close_timestamp", "complete"},
    "symbol_properties": {"contract_size", "tick_size", "tick_value", "profit_currency", "volume_min", "volume_max", "volume_step"},
    "fx_conversion": {"base_currency", "quote_currency", "rate", "side"},
}
RECORD_FIELDS = {
    "position_snapshot": {"record_id", "symbol_id", "direction", "volume", "floating_pnl", "currency"},
    "deal_history": {"record_id", "order_id", "position_id", "symbol_id", "direction", "volume", "gross", "costs", "currency", "source_timestamp"},
}


def _decimal(value):
    return isinstance(value, str) and len(value) <= 80 and bool(DECIMAL.fullmatch(value))


def _valid_volume(value):
    if not _decimal(value):
        return False
    try:
        number = Decimal(value)
        scale = max(0, -number.as_tuple().exponent)
        return number.is_finite() and number > 0 and number <= SYNTHETIC_VOLUME_MAX and scale <= SYNTHETIC_VOLUME_MAX_SCALE
    except (InvalidOperation, ValueError, OverflowError):
        return False


def _timestamp(value, optional=False):
    if optional and value is None:
        return True
    try:
        parse_timestamp(value)
        return True
    except CanonicalizationError:
        return False


def _payload_valid(kind, payload):
    if not isinstance(payload, dict) or set(payload) != PAYLOAD_FIELDS[kind]:
        return False
    if kind == "account_snapshot":
        return all(_decimal(payload[k]) for k in ("balance", "equity")) and valid_identifier(payload["currency"])
    if kind in ("position_snapshot", "deal_history"):
        key = "positions" if kind == "position_snapshot" else "deals"
        records = payload[key]
        if not isinstance(records, list) or any(not isinstance(r, dict) or set(r) != RECORD_FIELDS[kind] for r in records):
            return False
        ids = []
        for r in records:
            if not valid_identifier(r["record_id"]): return False
            ids.append(r["record_id"])
            if not valid_identifier(r["symbol_id"]) or r["direction"] not in ("BUY", "SELL") or not valid_identifier(r["currency"]): return False
            if not _valid_volume(r["volume"]): return False
            if kind == "position_snapshot":
                if not _decimal(r["floating_pnl"]): return False
            else:
                if not valid_identifier(r["order_id"]) or not valid_identifier(r["position_id"]) or not _decimal(r["gross"]): return False
                if not isinstance(r["costs"], list): return False
                for cost in r["costs"]:
                    if not isinstance(cost, dict) or set(cost) != {"component_id", "category", "amount", "currency"}: return False
                    if not all(valid_identifier(cost[k]) for k in ("component_id", "category", "currency")) or not _decimal(cost["amount"]): return False
                component_ids = [cost["component_id"] for cost in r["costs"]]
                if len(component_ids) != len(set(component_ids)): return False
                if not _timestamp(r["source_timestamp"]): return False
        return len(ids) == len(set(ids))
    if kind == "market_tick":
        if not all(_decimal(payload[k]) for k in ("bid", "ask", "last")) or not valid_identifier(payload["quote_currency"]): return False
        return Decimal(payload["bid"]) > 0 and Decimal(payload["ask"]) >= Decimal(payload["bid"]) and Decimal(payload["last"]) > 0
    if kind == "completed_m1_bar":
        if not all(_decimal(payload[k]) for k in ("open", "high", "low", "close", "volume")) or payload["complete"] is not True: return False
        if not _timestamp(payload["open_timestamp"]) or not _timestamp(payload["close_timestamp"]): return False
        return (parse_timestamp(payload["close_timestamp"]) > parse_timestamp(payload["open_timestamp"]) and
                (parse_timestamp(payload["close_timestamp"])-parse_timestamp(payload["open_timestamp"])).total_seconds() == 60 and
                Decimal(payload["volume"]) > 0 and Decimal(payload["high"]) >= max(Decimal(payload["open"]), Decimal(payload["close"])) and
                Decimal(payload["low"]) <= min(Decimal(payload["open"]), Decimal(payload["close"])))
    if kind == "symbol_properties":
        if not all(_decimal(payload[k]) for k in ("contract_size", "tick_size", "tick_value", "volume_min", "volume_max", "volume_step")) or not valid_identifier(payload["profit_currency"]): return False
        nums = [Decimal(payload[k]) for k in ("contract_size", "tick_size", "tick_value", "volume_min", "volume_max", "volume_step")]
        return all(x > 0 for x in nums) and nums[4] >= nums[3]
    if kind == "fx_conversion":
        return valid_identifier(payload["base_currency"]) and valid_identifier(payload["quote_currency"]) and _decimal(payload["rate"]) and Decimal(payload["rate"]) > 0 and payload["side"] in ("BID", "ASK", "MID")
    return False


def parse_envelope(data, policy):
    """Return `(immutable envelope or None, failure-code strings)`; never coerces wire data."""
    failures = []
    try:
        obj = parse_json(data, max_bytes=policy.max_envelope_bytes, max_depth=policy.max_nesting_depth, max_string_length=policy.max_string_length)
        if not isinstance(obj, dict) or set(obj) != FIELDS:
            return None, ["INVALID_SCHEMA"]
        if bytes(data) != canonical_json(obj, max_depth=policy.max_nesting_depth, max_string_length=policy.max_string_length):
            return None, ["INVALID_SCHEMA"]
        if obj["schema_version"] not in policy.accepted_schema_versions:
            return None, ["UNSUPPORTED_SCHEMA_VERSION"]
        if obj["evidence_type"] not in TYPES or obj["surface_id"] != obj["evidence_type"]:
            failures.append("INVALID_SCHEMA")
        try: evidence_class = EvidenceClass(obj["evidence_class"])
        except (ValueError, TypeError): evidence_class = None; failures.append("INVALID_SCHEMA")
        for field in ("evidence_id", "source_id", "account_id", "broker_id", "server_id", "capture_id", "surface_id"):
            if not valid_identifier(obj[field]): failures.append("INVALID_SCHEMA")
        for field in ("collector_id", "collector_version", "symbol_id", "query_id"):
            if obj[field] is not None and not valid_identifier(obj[field]): failures.append("INVALID_SCHEMA")
        if not _timestamp(obj["capture_timestamp"]) or not _timestamp(obj["source_timestamp"], optional=True): failures.append("INVALID_TIMESTAMP")
        for field in ("query_window_start", "query_window_end"):
            if not _timestamp(obj[field], optional=True): failures.append("INVALID_TIMESTAMP")
        if obj["broker_trade_date"] is not None:
            try: date.fromisoformat(obj["broker_trade_date"])
            except (TypeError, ValueError): failures.append("INVALID_BROKER_DATE")
            if not isinstance(obj["broker_trade_date"], str) or not DATE.fullmatch(obj["broker_trade_date"]): failures.append("INVALID_BROKER_DATE")
        if type(obj["sequence_number"]) is not int or obj["sequence_number"] < 1 or type(obj["high_watermark"]) is not int or obj["high_watermark"] < 1: failures.append("INVALID_SCHEMA")
        if type(obj["record_count"]) is not int or obj["record_count"] < 0 or obj["record_count"] > policy.max_record_count: failures.append("INVALID_SCHEMA")
        if not isinstance(obj["record_ids"], list) or any(not valid_identifier(x) for x in obj["record_ids"]): failures.append("INVALID_SCHEMA")
        elif len(obj["record_ids"]) != obj["record_count"]: failures.append("INVALID_SCHEMA")
        elif len(set(obj["record_ids"])) != len(obj["record_ids"]): failures.append("DUPLICATE_RECORD")
        if obj["hash_algorithm"] != "SHA-256" or not isinstance(obj["content_hash"], str) or not HASH.fullmatch(obj["content_hash"]): failures.append("INVALID_SCHEMA")
        if obj["schema_status"] != "UNVALIDATED": failures.append("INVALID_SCHEMA")
        if not isinstance(obj["parent_evidence_ids"], list) or any(not valid_identifier(x) for x in obj["parent_evidence_ids"]): failures.append("INVALID_SCHEMA")
        if isinstance(obj["parent_evidence_ids"], list) and all(valid_identifier(x) for x in obj["parent_evidence_ids"]) and len(obj["parent_evidence_ids"]) != len(set(obj["parent_evidence_ids"])): failures.append("INVALID_SCHEMA")
        if not isinstance(obj["completion_metadata"], dict): failures.append("INVALID_SCHEMA")
        if not isinstance(obj["validation_context"], dict) or set(obj["validation_context"]) != {"purpose"} or obj["validation_context"].get("purpose") != "SYNTHETIC_TEST_ONLY": failures.append("INVALID_SCHEMA")
        if obj["pagination_metadata"] is not None and not isinstance(obj["pagination_metadata"], dict): failures.append("INVALID_SCHEMA")
        if obj["signature_metadata"] is not None and not isinstance(obj["signature_metadata"], dict): failures.append("INVALID_SCHEMA")
        if obj["hmac_metadata"] is not None and not isinstance(obj["hmac_metadata"], dict): failures.append("INVALID_SCHEMA")
        if obj["evidence_class"] == EvidenceClass.A_BROKER_CRYPTOGRAPHIC.value and obj["signature_metadata"] is None: failures.append("SIGNATURE_MISSING")
        if obj["evidence_class"] == EvidenceClass.C_LOCAL_HMAC.value and obj["hmac_metadata"] is None: failures.append("HMAC_INVALID")
        if obj["evidence_class"] != EvidenceClass.A_BROKER_CRYPTOGRAPHIC.value and obj["signature_metadata"] is not None: failures.append("INVALID_SCHEMA")
        if obj["evidence_class"] != EvidenceClass.C_LOCAL_HMAC.value and obj["hmac_metadata"] is not None: failures.append("INVALID_SCHEMA")
        kind = obj["evidence_type"]
        volume_failure = None
        if kind in ("position_snapshot", "deal_history") and isinstance(obj["payload"], dict):
            collection = "positions" if kind == "position_snapshot" else "deals"
            records_for_volume = obj["payload"].get(collection)
            if isinstance(records_for_volume, list):
                for record in records_for_volume:
                    if isinstance(record, dict) and "volume" in record and not _valid_volume(record["volume"]):
                        volume_failure = "INVALID_POSITION_VOLUME" if kind == "position_snapshot" else "INVALID_DEAL_VOLUME"
                        failures.append(volume_failure)
                        break
        if kind in ("position_snapshot", "deal_history") and isinstance(obj["payload"], dict):
            records = obj["payload"].get("positions" if kind == "position_snapshot" else "deals", [])
            if isinstance(records, list):
                ids_in_payload = [r.get("record_id") for r in records if isinstance(r, dict)]
                if len(ids_in_payload) != len(set(ids_in_payload)): failures.append("DUPLICATE_RECORD")
        if not isinstance(obj["payload"], (dict, list)) or (not _payload_valid(kind, obj["payload"]) and volume_failure is None): failures.append("INVALID_SCHEMA")
        if kind in ("market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion") and not valid_identifier(obj["symbol_id"]): failures.append("INVALID_SCHEMA")
        if kind in ("account_snapshot", "position_snapshot", "deal_history") and obj["symbol_id"] is not None: failures.append("INVALID_SCHEMA")
        expected_ids = []
        if kind == "position_snapshot" and isinstance(obj["payload"], dict): expected_ids = [r.get("record_id") for r in obj["payload"].get("positions", []) if isinstance(r, dict)]
        if kind == "deal_history" and isinstance(obj["payload"], dict): expected_ids = [r.get("record_id") for r in obj["payload"].get("deals", []) if isinstance(r, dict)]
        if kind == "fx_conversion" and isinstance(obj["payload"], dict) and isinstance(obj["symbol_id"], str):
            if obj["symbol_id"] != obj["payload"].get("base_currency", "") + obj["payload"].get("quote_currency", ""):
                failures.append("INVALID_SCHEMA")
        if kind not in ("position_snapshot", "deal_history"): expected_ids = list(obj["record_ids"])
        if expected_ids != obj["record_ids"]: failures.append("INVALID_SCHEMA")
        if failures: return None, list(dict.fromkeys(failures))
        actual = content_digest(obj)
        if actual != obj["content_hash"]: return None, ["CONTENT_HASH_MISMATCH"]
        return EvidenceEnvelope(
            obj["schema_version"], obj["evidence_id"], evidence_class, kind, obj["source_id"],
            obj["collector_id"], obj["collector_version"], obj["account_id"], obj["broker_id"], obj["server_id"],
            obj["symbol_id"], obj["capture_id"], obj["capture_timestamp"], obj["source_timestamp"],
            obj["broker_trade_date"], obj["sequence_number"], obj["high_watermark"], obj["surface_id"],
            obj["query_id"], obj["query_window_start"], obj["query_window_end"],
            canonical_json(obj["pagination_metadata"]).decode("utf-8") if obj["pagination_metadata"] is not None else None,
            canonical_json(obj["completion_metadata"]).decode("utf-8"), obj["record_count"], tuple(obj["record_ids"]),
            canonical_json(obj["payload"]).decode("utf-8"), obj["content_hash"], obj["hash_algorithm"],
            canonical_json(obj["signature_metadata"]).decode("utf-8") if obj["signature_metadata"] is not None else None,
            canonical_json(obj["hmac_metadata"]).decode("utf-8") if obj["hmac_metadata"] is not None else None,
            tuple(obj["parent_evidence_ids"]), canonical_json(obj["validation_context"]).decode("utf-8"), obj["schema_status"]
        ), []
    except CanonicalizationError as exc:
        return None, [exc.code]
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return None, ["INVALID_SCHEMA"]


def surface_contract(evidence_type):
    from .models import SurfaceContract
    if evidence_type not in TYPES:
        raise ValueError("unsupported evidence type")
    symbol = evidence_type in ("market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion")
    return SurfaceContract(evidence_type, evidence_type, symbol, True, True, True)

