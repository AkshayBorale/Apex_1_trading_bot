"""Explicit exception hierarchy for the historical data pipeline.

Every failure mode is named so that callers cannot mistake a downgraded
dataset for a validated one.  Nothing here retries, logs or swallows errors;
the caller decides the dataset status.
"""


class HistoricalDataError(Exception):
    """Base class for every historical-data pipeline failure."""


class ConfigurationError(HistoricalDataError):
    """A pipeline setting is missing, malformed or mutually inconsistent."""


class NormalizationError(HistoricalDataError):
    """A source row cannot be converted into a canonical candle."""


class ConfigurationError(HistoricalDataError):
    """A pipeline setting is missing, malformed or mutually inconsistent."""


class NormalizationError(HistoricalDataError):
    """A source row cannot be converted into a canonical candle."""


class ProviderRegistryError(HistoricalDataError):
    """A provider entry is unknown, duplicated or internally inconsistent."""


class UnsupportedFormatError(HistoricalDataError):
    """No reader exists for the requested source format or timeframe."""


class SchemaError(HistoricalDataError):
    """The file structure does not match the declared provider layout."""


class RowParseError(HistoricalDataError):
    """A single source row cannot be parsed; the row number is preserved."""

    def __init__(self, message, *, row_number=None):
        self.row_number = row_number
        super().__init__(f"row {row_number}: {message}" if row_number else message)


class TimezoneError(HistoricalDataError):
    """The source timezone is undocumented, ambiguous or not convertible."""


class DownloadError(HistoricalDataError):
    """A transport-level download failed after bounded retries."""


class ChecksumMismatch(HistoricalDataError):
    """A downloaded or stored file does not match its recorded SHA-256."""


class RawFileMutationError(HistoricalDataError):
    """An existing raw dataset would be overwritten with different content."""


class StorageBudgetExceeded(HistoricalDataError):
    """The declared download/storage budget would be exceeded."""


class RepositoryError(HistoricalDataError):
    """The normalized store cannot be written or read as requested."""


class ManifestError(HistoricalDataError):
    """A manifest is incomplete or contains a fabricated/inconsistent value."""


class AcceptanceError(HistoricalDataError):
    """A dataset was requested at an acceptance level it did not earn."""
