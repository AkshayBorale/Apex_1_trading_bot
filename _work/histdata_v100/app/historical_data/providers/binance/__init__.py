"""Binance Spot historical kline provider.

Scope of this stage: BTCUSDT and ETHUSDT, interval ``1m``, completed UTC calendar
months, official ``data.binance.vision`` archives only.

The provider is offline by construction: archive and checksum retrieval are
injected callables supplied by ``tools/binance_historical_acquisition.py``.
"""
from .archive_resolver import (
    ARCHIVE_HOST,
    ArchiveTarget,
    SUPPORTED_INTERVALS,
    SUPPORTED_SYMBOLS,
    iter_targets,
    latest_complete_month,
    parse_month,
    require_complete_month,
    resolve,
)
from .checksum import (
    ChecksumVerdict,
    digest_for,
    parse_checksum_document,
    verify_file,
    verify_with_document,
)
from .client import (
    AcquisitionOutcome,
    BinanceArchiveClient,
    coverage_for,
    dataset_status_for,
)
from .exceptions import (
    ArchiveRangeError,
    BinanceProviderError,
    ChecksumDocumentError,
    ExtractionError,
    KlineSchemaError,
    UnsafeArchiveError,
    UnsupportedIntervalError,
    UnsupportedSymbolError,
)
from .kline_reader import (
    KLINE_COLUMNS,
    KlineRow,
    KlineScan,
    parse_kline_row,
    read_kline_rows,
    scan_kline_csv,
)
from .manifest import (
    ACQUISITION_STATUSES,
    AcquisitionManifest,
    completeness_label,
    completeness_percentage,
    coverage_document,
    quality_document,
    read_json,
    write_json,
)
from .normalizer import (
    CANONICAL_HEADER,
    normalize_row,
    normalize_rows,
    read_canonical_csv,
    write_canonical_csv,
)
from .zip_extractor import ExtractionResult, extract_single_csv

__all__ = [
    "ACQUISITION_STATUSES",
    "ARCHIVE_HOST",
    "AcquisitionManifest",
    "AcquisitionOutcome",
    "ArchiveRangeError",
    "ArchiveTarget",
    "BinanceArchiveClient",
    "BinanceProviderError",
    "CANONICAL_HEADER",
    "ChecksumDocumentError",
    "ChecksumVerdict",
    "ExtractionError",
    "ExtractionResult",
    "KLINE_COLUMNS",
    "KlineRow",
    "KlineScan",
    "KlineSchemaError",
    "SUPPORTED_INTERVALS",
    "SUPPORTED_SYMBOLS",
    "UnsafeArchiveError",
    "UnsupportedIntervalError",
    "UnsupportedSymbolError",
    "completeness_label",
    "completeness_percentage",
    "coverage_document",
    "coverage_for",
    "dataset_status_for",
    "digest_for",
    "extract_single_csv",
    "iter_targets",
    "latest_complete_month",
    "normalize_row",
    "normalize_rows",
    "parse_checksum_document",
    "parse_kline_row",
    "parse_month",
    "quality_document",
    "read_canonical_csv",
    "read_json",
    "read_kline_rows",
    "require_complete_month",
    "resolve",
    "scan_kline_csv",
    "verify_file",
    "verify_with_document",
    "write_canonical_csv",
    "write_json",
]
