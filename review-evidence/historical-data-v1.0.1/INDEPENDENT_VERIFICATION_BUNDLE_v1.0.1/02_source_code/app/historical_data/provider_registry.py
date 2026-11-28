"""Provider registry: documented, verified facts about each data source.

The static entries below record only what the provider documentation states
(verified on the date in ``verified_on``).  Coverage dates are *never* stored
here as claims: they are measured from the raw files during acquisition and
written into the generated registry JSON.
"""
import json
from pathlib import Path

from .enums import MarketType, PriceBasis, ProviderRole, SourceFormat, Suitability, Timeframe, VolumeType
from .exceptions import ManifestError, ProviderRegistryError
from .models import ProviderSpec

HISTDATA_DOC = "https://www.histdata.com/f-a-q/data-files-detailed-specification/"
HISTDATA_URL = "https://www.histdata.com/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/xauusd/{year}/{month}"
BINANCE_DOC = "https://github.com/binance/binance-public-data"
BINANCE_URL = "https://data.binance.vision/data/spot/monthly/klines/{symbol}/1m/{symbol}-1m-{year}-{month:02d}.zip"
DUKASCOPY_DOC = "https://www.dukascopy.com/swiss/english/marketwatch/historical/"
DUKASCOPY_URL = "https://datafeed.dukascopy.com/datafeed/XAUUSD/{year}/{month0:02d}/{day:02d}/{hour:02d}h_ticks.bi5"

RESEARCHED_PROVIDERS = (
    ProviderSpec(
        provider_id="histdata",
        provider_name="HistData.com",
        canonical_symbol="XAUUSD",
        source_symbol="XAUUSD",
        market_type=MarketType.CFD,
        quote_currency="USD",
        timeframes=(Timeframe.M1,),
        source_format=SourceFormat.HISTDATA_ASCII_M1,
        timezone_name="EST_NO_DST",
        has_bid_ask=False,
        has_spread=False,
        volume_type=VolumeType.UNAVAILABLE,
        price_basis=PriceBasis.BID,
        update_frequency="Monthly archives, refreshed about three times a month",
        cost="Free",
        registration_required=False,
        license="Free for personal/research use; redistributed feed with no warranty or certification",
        suitability=Suitability.HIGH,
        role=ProviderRole.PRIMARY,
        access_method="HTTPS form POST to /get.php with the per-page token (no account, no credentials)",
        documentation_url=HISTDATA_DOC,
        download_url_template=HISTDATA_URL,
        documented_coverage_note="Monthly ASCII M1 archives per instrument; gold (XAU/USD) is listed as an available pair",
        limitations=(
            "Bid-only OHLC; no ask and therefore no observed spread. The Volume column is "
            "delivered as zero for XAUUSD, so no tick volume or real volume is usable. "
            "Timestamps are fixed EST (UTC-5) with no daylight-saving adjustment."
        ),
        verified_on="2026-11-27",
        instrument_note="Spot gold CFD quote (XAU/USD), not COMEX futures.",
    ),
    ProviderSpec(
        provider_id="dukascopy",
        provider_name="Dukascopy Bank SA",
        canonical_symbol="XAUUSD",
        source_symbol="XAUUSD",
        market_type=MarketType.CFD,
        quote_currency="USD",
        timeframes=(Timeframe.M1, Timeframe.M5),
        source_format=SourceFormat.DUKASCOPY_BI5_TICKS,
        timezone_name="UTC",
        has_bid_ask=True,
        has_spread=True,
        volume_type=VolumeType.TICK,
        price_basis=PriceBasis.MID,
        update_frequency="Hourly .bi5 tick archives, static once published",
        cost="Free",
        registration_required=False,
        license="Free public historical feed for personal/research use; no warranty",
        suitability=Suitability.HIGH,
        role=ProviderRole.SECONDARY,
        access_method="Direct HTTPS GET of hourly LZMA-compressed .bi5 tick files",
        documentation_url=DUKASCOPY_DOC,
        download_url_template=DUKASCOPY_URL,
        documented_coverage_note="Hourly tick archives addressed by year/month/day/hour in UTC",
        limitations=(
            "Tick archives are heavy: one hour of XAUUSD ticks is roughly 20k-25k records. "
            "Only a bounded window is acquired here, so bid/ask spread evidence is limited to "
            "that window. The feed is a CFD quote, not an exchange book."
        ),
        verified_on="2026-11-27",
        instrument_note="Spot gold CFD with bid and ask; used for spread and OHLC cross-checks.",
    ),
    ProviderSpec(
        provider_id="binance",
        provider_name="Binance",
        canonical_symbol="BTCUSDT",
        source_symbol="BTCUSDT",
        market_type=MarketType.SPOT,
        quote_currency="USDT",
        timeframes=(Timeframe.M1, Timeframe.M5),
        source_format=SourceFormat.BINANCE_KLINES_CSV,
        timezone_name="UTC",
        has_bid_ask=False,
        has_spread=False,
        volume_type=VolumeType.REAL,
        price_basis=PriceBasis.TRADES,
        update_frequency="Monthly archives published in the first days of the following month",
        cost="Free",
        registration_required=False,
        license="Binance public data repository terms of use; free for research use",
        suitability=Suitability.HIGH,
        role=ProviderRole.PRIMARY,
        access_method="Direct HTTPS GET of monthly kline ZIP plus the provider's own SHA-256 CHECKSUM file",
        documentation_url=BINANCE_DOC,
        download_url_template=BINANCE_URL,
        documented_coverage_note="Monthly spot 1m klines from the pair's spot listing; every archive ships a .CHECKSUM file",
        limitations=(
            "The pair is BTC/USDT, not BTC/USD, so the canonical symbol keeps the USDT quote. "
            "basis, so the quote currency is recorded explicitly and never relabelled. "
            "Klines are trade prints with no bid/ask, so no observed spread is available."
        ),
        verified_on="2026-11-27",
        instrument_note="Centralised-exchange spot pair quoted in USDT; never relabelled to BTCUSD.",
    ),
    ProviderSpec(
        provider_id="binance",
        provider_name="Binance",
        canonical_symbol="ETHUSDT",
        source_symbol="ETHUSDT",
        market_type=MarketType.SPOT,
        quote_currency="USDT",
        timeframes=(Timeframe.M1, Timeframe.M5),
        source_format=SourceFormat.BINANCE_KLINES_CSV,
        timezone_name="UTC",
        has_bid_ask=False,
        has_spread=False,
        volume_type=VolumeType.REAL,
        price_basis=PriceBasis.TRADES,
        update_frequency="Monthly archives published in the first days of the following month",
        cost="Free",
        registration_required=False,
        license="Binance public data repository terms of use; free for research use",
        suitability=Suitability.HIGH,
        role=ProviderRole.PRIMARY,
        access_method="Direct HTTPS GET of monthly kline ZIP plus the provider's own SHA-256 CHECKSUM file",
        documentation_url=BINANCE_DOC,
        download_url_template=BINANCE_URL,
        documented_coverage_note="Monthly spot 1m klines from the pair's spot listing; every archive ships a .CHECKSUM file",
        limitations=(
            "The pair is ETH/USDT, not ETH/USD, so the canonical symbol keeps the USDT quote. "
            "Klines are trade prints with no bid/ask, so no observed spread is available."
        ),
        verified_on="2026-11-27",
        instrument_note="Centralised-exchange spot pair quoted in USDT; never relabelled to ETHUSD.",
    ),
    ProviderSpec(
        provider_id="kraken",
        provider_name="Kraken",
        canonical_symbol="BTCUSD",
        source_symbol="XBTUSD",
        market_type=MarketType.EXCHANGE,
        quote_currency="USD",
        timeframes=(Timeframe.M1,),
        source_format=SourceFormat.APEX_CANONICAL_CSV,
        timezone_name="UTC",
        has_bid_ask=False,
        has_spread=False,
        volume_type=VolumeType.REAL,
        price_basis=PriceBasis.TRADES,
        update_frequency="REST OHLC endpoint retains a rolling window only",
        cost="Free",
        registration_required=False,
        license="Kraken public market-data API terms",
        suitability=Suitability.LOW,
        role=ProviderRole.COMPARISON_ONLY,
        access_method="Public REST OHLC endpoint (no bulk archive)",
        documentation_url="https://docs.kraken.com/api/docs/rest-api/get-ohlc-data",
        download_url_template="https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=1",
        documented_coverage_note="Rolling recent window only; no historical bulk archive",
        limitations="Cannot supply multi-month history, so it is a spot-check comparison only, never a bulk source.",
        verified_on="2026-11-27",
        instrument_note="True USD quote, but history is limited to a rolling window.",
    ),
    ProviderSpec(
        provider_id="coinbase",
        provider_name="Coinbase Exchange",
        canonical_symbol="BTCUSD",
        source_symbol="BTC-USD",
        market_type=MarketType.EXCHANGE,
        quote_currency="USD",
        timeframes=(Timeframe.M1,),
        source_format=SourceFormat.APEX_CANONICAL_CSV,
        timezone_name="UTC",
        has_bid_ask=False,
        has_spread=False,
        volume_type=VolumeType.REAL,
        price_basis=PriceBasis.TRADES,
        update_frequency="REST candles endpoint, small per-request window",
        cost="Free",
        registration_required=False,
        license="Coinbase Exchange public market-data terms",
        suitability=Suitability.LOW,
        role=ProviderRole.COMPARISON_ONLY,
        access_method="Public REST candles endpoint",
        documentation_url="https://docs.cdp.coinbase.com/exchange/reference/exchangerestapi_getproductcandles",
        download_url_template="https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=60",
        documented_coverage_note="Per-request window of a few hundred candles; no bulk archive",
        limitations="Per-request window makes multi-month acquisition impractical; comparison only.",
        verified_on="2026-11-27",
        instrument_note="True USD quote, limited depth.",
    ),
)


class ProviderRegistry:
    """Ordered registry keyed by (provider_id, source_symbol)."""

    def __init__(self, specs=()):
        self._specs = {}
        for spec in specs:
            self.add(spec)

    def add(self, spec):
        if not isinstance(spec, ProviderSpec):
            raise ProviderRegistryError("ProviderSpec required")
        if spec.key in self._specs:
            raise ProviderRegistryError(f"duplicate provider entry: {spec.key}")
        self._specs[spec.key] = spec
        return spec

    def get(self, provider_id, source_symbol=None):
        matches = [spec for key, spec in self._specs.items()
                   if key[0] == provider_id and (source_symbol is None or key[1] == source_symbol)]
        if not matches:
            raise ProviderRegistryError(f"unknown provider: {provider_id}/{source_symbol}")
        if len(matches) > 1:
            raise ProviderRegistryError(f"ambiguous provider entry: {provider_id}/{source_symbol}")
        return matches[0]

    def for_symbol(self, canonical_symbol, role=None):
        return tuple(spec for spec in self._specs.values()
                     if spec.canonical_symbol == canonical_symbol
                     and (role is None or spec.role is role))

    def primary_for(self, canonical_symbol):
        primaries = self.for_symbol(canonical_symbol, ProviderRole.PRIMARY)
        if len(primaries) != 1:
            raise ProviderRegistryError(
                f"{canonical_symbol} must have exactly one primary provider, found {len(primaries)}")
        return primaries[0]

    def symbols(self):
        return tuple(sorted({spec.canonical_symbol for spec in self._specs.values()}))

    def specs(self):
        return tuple(self._specs.values())

    def to_dict(self):
        return {
            "schema_version": "1.0",
            "generated_by": "app.historical_data.provider_registry",
            "coverage_policy": "coverage dates are measured from downloaded files, never declared",
            "providers": [spec_to_dict(spec) for spec in self._specs.values()],
        }

    def write(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return path


def spec_to_dict(spec):
    return {
        "provider_id": spec.provider_id,
        "provider_name": spec.provider_name,
        "canonical_symbol": spec.canonical_symbol,
        "source_symbol": spec.source_symbol,
        "market_type": spec.market_type.value,
        "quote_currency": spec.quote_currency,
        "timeframes": [frame.value for frame in spec.timeframes],
        "source_format": spec.source_format.value,
        "timezone_name": spec.timezone_name,
        "has_bid_ask": spec.has_bid_ask,
        "has_spread": spec.has_spread,
        "volume_type": spec.volume_type.value,
        "price_basis": spec.price_basis.value,
        "update_frequency": spec.update_frequency,
        "cost": spec.cost,
        "registration_required": spec.registration_required,
        "license": spec.license,
        "suitability": spec.suitability.value,
        "role": spec.role.value,
        "access_method": spec.access_method,
        "documentation_url": spec.documentation_url,
        "download_url_template": spec.download_url_template,
        "documented_coverage_note": spec.documented_coverage_note,
        "limitations": spec.limitations,
        "verified_on": spec.verified_on,
        "instrument_note": spec.instrument_note,
    }


def build_default_registry():
    return ProviderRegistry(RESEARCHED_PROVIDERS)


def load_registry(path):
    """Read a generated registry JSON and rebuild the specs from it."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != "1.0":
        raise ManifestError("unsupported provider registry schema_version")
    registry = ProviderRegistry()
    for raw in payload.get("providers", []):
        try:
            registry.add(ProviderSpec(
                provider_id=raw["provider_id"],
                provider_name=raw["provider_name"],
                canonical_symbol=raw["canonical_symbol"],
                source_symbol=raw["source_symbol"],
                market_type=MarketType(raw["market_type"]),
                quote_currency=raw["quote_currency"],
                timeframes=tuple(Timeframe(value) for value in raw["timeframes"]),
                source_format=SourceFormat(raw["source_format"]),
                timezone_name=raw["timezone_name"],
                has_bid_ask=raw["has_bid_ask"],
                has_spread=raw["has_spread"],
                volume_type=VolumeType(raw["volume_type"]),
                price_basis=PriceBasis(raw["price_basis"]),
                update_frequency=raw["update_frequency"],
                cost=raw["cost"],
                registration_required=raw["registration_required"],
                license=raw["license"],
                suitability=Suitability(raw["suitability"]),
                role=ProviderRole(raw["role"]),
                access_method=raw["access_method"],
                documentation_url=raw["documentation_url"],
                download_url_template=raw["download_url_template"],
                documented_coverage_note=raw["documented_coverage_note"],
                limitations=raw["limitations"],
                verified_on=raw["verified_on"],
                instrument_note=raw.get("instrument_note", ""),
            ))
        except KeyError as exc:
            raise ManifestError(f"provider registry entry missing field: {exc}") from None
    return registry
