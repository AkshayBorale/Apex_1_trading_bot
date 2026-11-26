"""Strict canonical JSON and duplicate-safe parsing for evidence bytes."""
import json
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

MAX_INT = (1 << 63) - 1
MIN_INT = -(1 << 63)
_UTC_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")


class CanonicalizationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _string(value: str) -> None:
    try:
        value.encode("utf-8", "strict")
    except UnicodeError as exc:
        raise CanonicalizationError("INVALID_ENCODING", "invalid Unicode scalar") from exc
    if unicodedata.normalize("NFC", value) != value:
        raise CanonicalizationError("INVALID_SCHEMA", "strings must already be NFC normalized")


def _validate(value: Any, depth: int, max_depth: int, max_string_length: int) -> None:
    if depth > max_depth:
        raise CanonicalizationError("INVALID_SCHEMA", "maximum nesting depth exceeded")
    if value is None or type(value) is bool:
        return
    if type(value) is int:
        if value < MIN_INT or value > MAX_INT:
            raise CanonicalizationError("INVALID_SCHEMA", "integer outside signed 64-bit range")
        return
    if type(value) is float:
        raise CanonicalizationError("INVALID_SCHEMA", "floating point values are unsupported; use decimal strings")
    if isinstance(value, str):
        _string(value)
        if len(value) > max_string_length:
            raise CanonicalizationError("INVALID_SCHEMA", "string exceeds configured limit")
        return
    if isinstance(value, list):
        for item in value:
            _validate(item, depth + 1, max_depth, max_string_length)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalizationError("INVALID_SCHEMA", "object keys must be strings")
            _string(key)
            if len(key) > max_string_length:
                raise CanonicalizationError("INVALID_SCHEMA", "object key exceeds configured limit")
            _validate(item, depth + 1, max_depth, max_string_length)
        return
    raise CanonicalizationError("INVALID_SCHEMA", "unsupported JSON value type")


def canonical_json(value: Any, *, max_depth: int = 32, max_string_length: int = 4096) -> bytes:
    """UTF-8, NFC, sorted code-point keys, no insignificant whitespace, no floats.

    Arrays retain their order for every evidence type. Fractional and monetary
    values are decimal strings with schema-specific grammar, never binary floats.
    """
    _validate(value, 0, max_depth, max_string_length)
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    try:
        return text.encode("utf-8", "strict")
    except UnicodeError as exc:
        raise CanonicalizationError("INVALID_ENCODING", "cannot encode canonical JSON") from exc


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CanonicalizationError("DUPLICATE_JSON_KEY", "duplicate JSON object key")
        result[key] = value
    return result


def _constant(_value):
    raise CanonicalizationError("INVALID_SCHEMA", "NaN and Infinity are unsupported")


def _float(_value):
    raise CanonicalizationError("INVALID_SCHEMA", "floating point values are unsupported")


def parse_json(data: bytes, *, max_bytes: int, max_depth: int, max_string_length: int):
    if not isinstance(data, (bytes, bytearray)):
        raise CanonicalizationError("INVALID_ENCODING", "wire data must be bytes")
    if len(data) > max_bytes:
        raise CanonicalizationError("INVALID_SCHEMA", "envelope exceeds byte limit")
    try:
        text = bytes(data).decode("utf-8", "strict")
    except UnicodeError as exc:
        raise CanonicalizationError("INVALID_ENCODING", "wire data is not strict UTF-8") from exc
    try:
        value = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant, parse_float=_float)
    except CanonicalizationError:
        raise
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise CanonicalizationError("INVALID_SCHEMA", "malformed JSON") from exc
    _validate(value, 0, max_depth, max_string_length)
    return value


def format_timestamp(value: datetime) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise CanonicalizationError("NAIVE_TIMESTAMP", "timezone-aware datetime required")
    utc = value.astimezone(timezone.utc)
    return f"{utc.year:04d}-{utc.month:02d}-{utc.day:02d}T{utc.hour:02d}:{utc.minute:02d}:{utc.second:02d}.{utc.microsecond:06d}Z"


def parse_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not _UTC_TIMESTAMP.fullmatch(value):
        raise CanonicalizationError("INVALID_TIMESTAMP", "timestamp must be canonical UTC RFC3339 with six fractional digits")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise CanonicalizationError("INVALID_TIMESTAMP", "invalid calendar timestamp") from exc
