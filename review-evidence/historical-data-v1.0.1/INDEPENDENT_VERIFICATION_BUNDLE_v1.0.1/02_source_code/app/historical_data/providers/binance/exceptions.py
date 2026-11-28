"""Failure modes specific to the Binance Spot archive provider."""
from ...exceptions import HistoricalDataError


class BinanceProviderError(HistoricalDataError):
    """Base class for every Binance provider failure."""


class UnsupportedSymbolError(BinanceProviderError):
    """The requested symbol is not a supported Binance Spot pair in this stage."""


class UnsupportedIntervalError(BinanceProviderError):
    """The requested interval has no verified Binance archive layout."""


class ArchiveRangeError(BinanceProviderError):
    """The requested month range is inverted, malformed or not yet complete."""


class ChecksumDocumentError(BinanceProviderError):
    """The provider checksum document is missing, malformed or ambiguous."""


class UnsafeArchiveError(BinanceProviderError):
    """A ZIP entry would escape the extraction directory or is not expected."""


class ExtractionError(BinanceProviderError):
    """The archive could not be extracted or failed its CRC check."""


class KlineSchemaError(BinanceProviderError):
    """A kline row does not match the verified Binance Spot layout."""
