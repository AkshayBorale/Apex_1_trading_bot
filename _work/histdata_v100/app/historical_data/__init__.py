"""Historical market-data acquisition, validation and import pipeline.

This package is the offline core: it never opens a socket, never talks to a
broker and never imports a network library.  A transport object is injected by
the caller (see ``tools/historical_data_download.py``), so the validation and
normalization logic stays reproducible and auditable.

Raw provider files are preserved untouched; canonical datasets and their
provenance manifests are produced beside them.
"""
from .enums import (
    ACCEPTANCE_RANK,
    AcceptanceStatus,
    AggregationPolicy,
    CandleQuality,
    DatasetStatus,
    GapClass,
    MarketType,
    OutlierClass,
    PriceBasis,
    ProviderRole,
    SourceFormat,
    Suitability,
    Timeframe,
    VolumeType,
)
from .exceptions import (
    AcceptanceError,
    ChecksumMismatch,
    ConfigurationError,
    DownloadError,
    HistoricalDataError,
    ManifestError,
    NormalizationError,
    ProviderRegistryError,
    RawFileMutationError,
    RepositoryError,
    RowParseError,
    SchemaError,
    StorageBudgetExceeded,
    TimezoneError,
    UnsupportedFormatError,
)
from .models import (
    CandleRecord,
    DatasetManifest,
    DownloadRecord,
    FileInspection,
    GapRecord,
    ObservedCoverage,
    ProviderSpec,
    SupportCandle,
    ValidationSummary,
)

__all__ = [
    "ACCEPTANCE_RANK",
    "AcceptanceError",
    "AcceptanceStatus",
    "AggregationPolicy",
    "CandleQuality",
    "CandleRecord",
    "ChecksumMismatch",
    "ConfigurationError",
    "DatasetManifest",
    "DatasetStatus",
    "DownloadError",
    "DownloadRecord",
    "FileInspection",
    "GapClass",
    "GapRecord",
    "HistoricalDataError",
    "ManifestError",
    "MarketType",
    "NormalizationError",
    "ObservedCoverage",
    "OutlierClass",
    "PriceBasis",
    "ProviderRegistryError",
    "ProviderRole",
    "ProviderSpec",
    "RawFileMutationError",
    "RepositoryError",
    "RowParseError",
    "SchemaError",
    "SourceFormat",
    "StorageBudgetExceeded",
    "Suitability",
    "SupportCandle",
    "Timeframe",
    "TimezoneError",
    "UnsupportedFormatError",
    "ValidationSummary",
    "VolumeType",
]
