"""Acquisition manifest and quality/coverage reports for one monthly archive.

The manifest is the evidence record for exactly one month.  It states what was
downloaded, what the provider published, what was verified locally, what was
parsed, and what the data quality actually was.  Two rules are enforced in the
constructor rather than left to the writer:

* a manifest may not claim ``VERIFIED`` unless the provider checksum was
  actually compared and matched;
* a month is never described as complete while minutes are missing.

Serialization is deterministic: sorted keys, fixed indentation, no timestamps
of the report's own creation inside the digest-relevant fields.
"""
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .archive_resolver import SUPPORTED_SYMBOLS
from .checksum import CHECKSUM_STATUSES, STATUS_VERIFIED
from .exceptions import BinanceProviderError

MANIFEST_SCHEMA_VERSION = "1.0"
PROVIDER_SCHEMA_VERSION = "binance-spot-monthly-klines-1m-v1"
NORMALIZER_VERSION = "1.0.0"
VALIDATION_VERSION = "1.0.0"
PIPELINE_VERSION = "1.0.1"

STATUS_AVAILABLE = "AVAILABLE"
STATUS_DOWNLOADED = "DOWNLOADED"
STATUS_VERIFIED = "VERIFIED"
STATUS_ALREADY_VERIFIED = "ALREADY_VERIFIED"
STATUS_NOT_AVAILABLE = "NOT_AVAILABLE"
STATUS_DOWNLOAD_FAILED = "DOWNLOAD_FAILED"
STATUS_CHECKSUM_FAILED = "CHECKSUM_FAILED"
STATUS_EXTRACTION_FAILED = "EXTRACTION_FAILED"
STATUS_VALIDATION_FAILED = "VALIDATION_FAILED"

ACQUISITION_STATUSES = (
    STATUS_AVAILABLE, STATUS_DOWNLOADED, STATUS_VERIFIED, STATUS_ALREADY_VERIFIED,
    STATUS_NOT_AVAILABLE, STATUS_DOWNLOAD_FAILED, STATUS_CHECKSUM_FAILED,
    STATUS_EXTRACTION_FAILED, STATUS_VALIDATION_FAILED,
)

#: Statuses that assert the provider checksum was compared and matched.
VERIFIED_STATUSES = (STATUS_VERIFIED, STATUS_ALREADY_VERIFIED)

COMPLETE = "COMPLETE"
PARTIAL = "PARTIAL"
WITH_GAPS = "WITH_GAPS"
UNVERIFIED = "UNVERIFIED"
FAILED = "FAILED"


def _iso(value):
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def completeness_percentage(observed, expected):
    """Return the observed/expected ratio as a fixed 4-decimal string."""
    if expected <= 0:
        return "0.0000"
    ratio = (Decimal(observed) / Decimal(expected)) * Decimal(100)
    return str(ratio.quantize(Decimal("0.0001")))


def completeness_label(manifest):
    """Classify coverage without ever calling partial data complete."""
    if manifest.acquisition_status in (STATUS_NOT_AVAILABLE, STATUS_DOWNLOAD_FAILED,
                                       STATUS_CHECKSUM_FAILED, STATUS_EXTRACTION_FAILED,
                                       STATUS_VALIDATION_FAILED):
        return FAILED
    if manifest.acquisition_status not in VERIFIED_STATUSES:
        return UNVERIFIED
    if manifest.record_count == 0:
        return FAILED
    if manifest.missing_minute_count:
        return WITH_GAPS
    if manifest.invalid_row_count or manifest.duplicate_count or manifest.conflicting_timestamp_count:
        return PARTIAL
    return COMPLETE


@dataclass(frozen=True)
class AcquisitionManifest:
    """Machine-readable provenance and quality record for one monthly archive."""

    provider: str
    market_type: str
    symbol: str
    base_asset: str
    quote_asset: str
    timeframe: str
    year: int
    month: int
    source_url: str
    checksum_url: str
    download_timestamp_utc: datetime
    archive_filename: str
    archive_bytes: int
    archive_sha256: str
    official_checksum_filename: str
    official_checksum_value: str
    official_checksum_status: str
    extracted_filename: str
    extracted_csv_sha256: str
    normalized_filename: str
    normalized_sha256: str
    provider_schema_version: str
    normalizer_version: str
    validation_version: str
    record_count: int
    first_timestamp_utc: object
    last_timestamp_utc: object
    expected_minutes: int
    observed_minutes: int
    missing_minute_count: int
    unexplained_missing_minutes: int
    unverified_closure_minutes: int
    duplicate_count: int
    conflicting_timestamp_count: int
    invalid_row_count: int
    max_gap_minutes: int
    completeness_percentage: str
    acquisition_status: str
    detail: str = ""
    gap_count: int = 0
    validation_codes: tuple = ()
    warnings: tuple = ()
    acquisition_id: str = ""
    manifest_schema_version: str = MANIFEST_SCHEMA_VERSION
    pipeline_version: str = PIPELINE_VERSION

    def __post_init__(self):
        if self.provider != "binance":
            raise BinanceProviderError("this manifest builder is Binance-specific")
        if self.market_type != "SPOT":
            raise BinanceProviderError("Binance archive data is Spot; another market type is a lie")
        if self.symbol not in SUPPORTED_SYMBOLS:
            raise BinanceProviderError(f"unsupported symbol in manifest: {self.symbol!r}")
        if self.timeframe != "M1":
            raise BinanceProviderError("only M1 is acquired in this stage")
        if self.official_checksum_status not in CHECKSUM_STATUSES:
            raise BinanceProviderError(
                f"unknown checksum status: {self.official_checksum_status!r}")
        if self.acquisition_status not in ACQUISITION_STATUSES:
            raise BinanceProviderError(f"unknown acquisition status: {self.acquisition_status!r}")
        if self.acquisition_status in VERIFIED_STATUSES:
            if self.official_checksum_status != STATUS_VERIFIED:
                raise BinanceProviderError(
                    "a verified acquisition requires a matched provider checksum")
            if self.official_checksum_value != self.archive_sha256:
                raise BinanceProviderError(
                    "a verified acquisition must record the matched provider digest")
        for name in ("archive_bytes", "record_count", "expected_minutes", "observed_minutes",
                     "missing_minute_count", "unexplained_missing_minutes",
                     "unverified_closure_minutes", "duplicate_count",
                     "conflicting_timestamp_count", "invalid_row_count", "max_gap_minutes",
                     "gap_count"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise BinanceProviderError(f"{name} must be a nonnegative integer")
        for name in ("archive_sha256", "official_checksum_value", "extracted_csv_sha256",
                     "normalized_sha256"):
            value = getattr(self, name)
            if value and (len(value) != 64 or any(c not in "0123456789abcdef" for c in value)):
                raise BinanceProviderError(f"{name} must be a lowercase hex SHA-256 digest")
        if self.missing_minute_count > self.expected_minutes:
            raise BinanceProviderError("missing minutes cannot exceed expected minutes")
        if self.observed_minutes > self.expected_minutes:
            raise BinanceProviderError("observed minutes cannot exceed expected minutes")
        if self.download_timestamp_utc.tzinfo is None:
            raise BinanceProviderError("download_timestamp_utc must be timezone-aware")
        for name in ("first_timestamp_utc", "last_timestamp_utc"):
            value = getattr(self, name)
            if value is not None and value.tzinfo is None:
                raise BinanceProviderError(f"{name} must be timezone-aware or None")

    @property
    def month_key(self):
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def computed_acquisition_id(self):
        return self.acquisition_id or (
            f"binance-spot-{self.symbol}-1m-{self.year:04d}-{self.month:02d}")

    @property
    def quality_label(self):
        return completeness_label(self)

    def to_dict(self):
        return {
            "manifest_schema_version": self.manifest_schema_version,
            "acquisition_id": self.computed_acquisition_id,
            "pipeline_version": self.pipeline_version,
            "provider": self.provider,
            "market_type": self.market_type,
            "symbol": self.symbol,
            "base_asset": self.base_asset,
            "quote_asset": self.quote_asset,
            "timeframe": self.timeframe,
            "year": self.year,
            "month": self.month,
            "month_key": self.month_key,
            "source_url": self.source_url,
            "checksum_url": self.checksum_url,
            "download_timestamp_utc": _iso(self.download_timestamp_utc),
            "archive_filename": self.archive_filename,
            "archive_bytes": self.archive_bytes,
            "archive_sha256": self.archive_sha256,
            "official_checksum_filename": self.official_checksum_filename,
            "official_checksum_value": self.official_checksum_value,
            "official_checksum_status": self.official_checksum_status,
            "extracted_filename": self.extracted_filename,
            "extracted_csv_sha256": self.extracted_csv_sha256,
            "normalized_filename": self.normalized_filename,
            "normalized_sha256": self.normalized_sha256,
            "provider_schema_version": self.provider_schema_version,
            "normalizer_version": self.normalizer_version,
            "validation_version": self.validation_version,
            "record_count": self.record_count,
            "first_timestamp_utc": _iso(self.first_timestamp_utc),
            "last_timestamp_utc": _iso(self.last_timestamp_utc),
            "expected_minutes": self.expected_minutes,
            "observed_minutes": self.observed_minutes,
            "missing_minute_count": self.missing_minute_count,
            "unexplained_missing_minutes": self.unexplained_missing_minutes,
            "unverified_closure_minutes": self.unverified_closure_minutes,
            "duplicate_count": self.duplicate_count,
            "conflicting_timestamp_count": self.conflicting_timestamp_count,
            "invalid_row_count": self.invalid_row_count,
            "gap_count": self.gap_count,
            "max_gap_minutes": self.max_gap_minutes,
            "completeness_percentage": self.completeness_percentage,
            "quality_label": self.quality_label,
            "acquisition_status": self.acquisition_status,
            "validation_codes": dict(self.validation_codes),
            "warnings": list(self.warnings),
            "detail": self.detail,
        }


def write_json(document, path):
    """Write deterministic JSON atomically and return the path."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    temporary = target.parent / f".{target.name}.{uuid.uuid4().hex}.partial"
    try:
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, target)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
    return target


def read_json(path):
    """Read a JSON document, returning ``{}`` when the file does not exist."""
    target = Path(path)
    if not target.is_file():
        return {}
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return document if isinstance(document, dict) else {}


def quality_document(manifest):
    """The per-month quality report: what was expected, seen and refused."""
    return {
        "report_type": "BINANCE_SPOT_M1_MONTHLY_QUALITY",
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "acquisition_id": manifest.computed_acquisition_id,
        "symbol": manifest.symbol,
        "market_type": manifest.market_type,
        "timeframe": manifest.timeframe,
        "month_key": manifest.month_key,
        "expected_m1_intervals": manifest.expected_minutes,
        "observed_m1_intervals": manifest.observed_minutes,
        "missing_m1_intervals": manifest.missing_minute_count,
        "gap_count": manifest.gap_count,
        "max_gap_minutes": manifest.max_gap_minutes,
        "unexplained_missing_minutes": manifest.unexplained_missing_minutes,
        "unverified_closure_minutes": manifest.unverified_closure_minutes,
        "exact_duplicate_rows": manifest.duplicate_count,
        "conflicting_timestamp_rows": manifest.conflicting_timestamp_count,
        "invalid_rows": manifest.invalid_row_count,
        "quarantined_rows": manifest.invalid_row_count + manifest.conflicting_timestamp_count,
        "first_valid_timestamp_utc": _iso(manifest.first_timestamp_utc),
        "last_valid_timestamp_utc": _iso(manifest.last_timestamp_utc),
        "data_completeness_percentage": manifest.completeness_percentage,
        "quality_label": manifest.quality_label,
        "source_archive_verification_status": manifest.official_checksum_status,
        "acquisition_status": manifest.acquisition_status,
        "validation_codes": dict(manifest.validation_codes),
        "warnings": list(manifest.warnings),
    }


def coverage_document(manifests, symbol, interval, start_month, end_month, run_timestamp_utc):
    """Aggregate per-month manifests into one honest coverage report."""
    months = []
    for manifest in manifests:
        months.append({
            "month_key": manifest.month_key,
            "acquisition_status": manifest.acquisition_status,
            "quality_label": manifest.quality_label,
            "official_checksum_status": manifest.official_checksum_status,
            "record_count": manifest.record_count,
            "expected_minutes": manifest.expected_minutes,
            "observed_minutes": manifest.observed_minutes,
            "missing_minute_count": manifest.missing_minute_count,
            "completeness_percentage": manifest.completeness_percentage,
            "max_gap_minutes": manifest.max_gap_minutes,
        })
    attempted = len(months)
    verified = sum(1 for item in months if item["acquisition_status"] in VERIFIED_STATUSES)
    failed = sum(1 for item in months if item["acquisition_status"] in (
        STATUS_NOT_AVAILABLE, STATUS_DOWNLOAD_FAILED, STATUS_CHECKSUM_FAILED,
        STATUS_EXTRACTION_FAILED, STATUS_VALIDATION_FAILED))
    return {
        "report_type": "BINANCE_SPOT_M1_COVERAGE",
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "run_timestamp_utc": _iso(run_timestamp_utc),
        "provider": "binance",
        "market_type": "SPOT",
        "symbol": symbol,
        "interval": interval,
        "requested_start_month": start_month,
        "requested_end_month": end_month,
        "months_requested": attempted,
        "months_verified": verified,
        "months_failed_or_unavailable": failed,
        "candles_total": sum(item["record_count"] for item in months),
        "missing_minutes_total": sum(item["missing_minute_count"] for item in months),
        "first_timestamp_utc": _iso(min(
            (item.first_timestamp_utc for item in manifests
             if item.first_timestamp_utc is not None), default=None)),
        "last_timestamp_utc": _iso(max(
            (item.last_timestamp_utc for item in manifests
             if item.last_timestamp_utc is not None), default=None)),
        "complete_months": sum(1 for item in months if item["quality_label"] == COMPLETE),
        "months": months,
    }
