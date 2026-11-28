"""Tests for the Binance Spot historical kline provider.

No test touches the network: transport is mocked with in-memory responses and
every archive is a synthetic ZIP built inside the test.  The synthetic rows are
labelled as fixtures and must never be presented as real market data.

The suite covers the resolver, the checksum document, the hardened downloader,
safe ZIP extraction, the kline reader, duplicate/gap handling, the acquisition
manifest, the end-to-end pipeline for both supported pairs, partial failures,
re-run idempotence and the CLI.
"""
import hashlib
import io
import json
import urllib.error
import zipfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.historical_data.checksums import sha256_file
from app.historical_data.enums import GapClass, MarketType
from app.historical_data.gap_detector import detect_gaps
from app.historical_data.market_calendar import CRYPTO_CALENDAR
from app.historical_data.providers.binance import (
    ARCHIVE_HOST,
    ArchiveRangeError,
    ArchiveTarget,
    BinanceArchiveClient,
    ChecksumDocumentError,
    ExtractionError,
    KlineSchemaError,
    UnsafeArchiveError,
    UnsupportedIntervalError,
    UnsupportedSymbolError,
    digest_for,
    extract_single_csv,
    iter_targets,
    latest_complete_month,
    normalize_rows,
    parse_checksum_document,
    parse_kline_row,
    parse_month,
    quality_document,
    read_canonical_csv,
    read_kline_rows,
    require_complete_month,
    resolve,
    scan_kline_csv,
    write_canonical_csv,
)
from app.historical_data.providers.binance.archive_resolver import SUPPORTED_SYMBOLS
from app.historical_data.providers.binance.kline_reader import KLINE_WIDTH
from app.historical_data.providers.binance.manifest import (
    AcquisitionManifest,
    completeness_label,
    completeness_percentage,
)
from app.historical_data.validation import ValidationPolicy, validate_dataset

FIXTURE_MONTH = (2026, 10)
FIXTURE_SYMBOL = "BTCUSDT"


# --------------------------------------------------------------------- helpers
def month_target(symbol=FIXTURE_SYMBOL, year=2026, month=10):
    return resolve(symbol, "1m", year, month)


def epoch_text(moment, microseconds=False):
    seconds = int(moment.timestamp())
    return str(seconds * (1_000_000 if microseconds else 1_000))


def kline_row(
    moment,
    *,
    price="100.5",
    microseconds=False,
    volume="1.25",
    trades="7",
    quote_volume="125.625",
    taker_base="0.5",
    taker_quote="50.25",
    close_offset_ms=59_999,
):
    """One synthetic kline line in the verified 12-column layout."""
    divisor = 1_000 if not microseconds else 1_000_000
    open_text = epoch_text(moment, microseconds=microseconds)
    close_value = int(open_text) + close_offset_ms * (divisor // 1_000)
    return ",".join((
        open_text, price, price, price, price, volume, str(close_value),
        quote_volume, trades, taker_base, taker_quote, "0",
    ))


def build_csv(start_utc, count, *, minutes=None, microseconds=False, price="100.5", **row_kwargs):
    """Build a synthetic monthly CSV; ``minutes`` overrides which offsets appear."""
    offsets = range(count) if minutes is None else minutes
    lines = []
    for offset in offsets:
        moment = start_utc + timedelta(minutes=offset)
        lines.append(kline_row(moment, price=price, microseconds=microseconds, **row_kwargs))
    return "\n".join(lines) + "\n"


def zip_bytes(csv_text, filename, extra=()):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as handle:
        handle.writestr(filename, csv_text)
        for name, payload in extra:
            handle.writestr(name, payload)
    return buffer.getvalue()


def write_zip(path, csv_text, filename, extra=()):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(zip_bytes(csv_text, filename, extra=extra))
    return path


class FakeResponse:
    """Minimal stand-in for the urllib response object."""

    def __init__(self, payload=b"", status=200, url=None, headers=None,
                 fail_after=None, declared_length=None):
        self._payload = payload
        self._offset = 0
        self.status = status
        self._url = url
        self.headers = dict(headers or {})
        if declared_length is not None:
            self.headers["Content-Length"] = str(declared_length)
        elif headers is None:
            self.headers["Content-Length"] = str(len(payload))
        self._fail_after = fail_after

    def read(self, size=-1):
        if self._fail_after is not None and self._offset >= self._fail_after:
            raise OSError("connection reset by peer")
        chunk = self._payload[self._offset:self._offset + (size if size > 0 else len(self._payload))]
        self._offset += len(chunk)
        return chunk

    def geturl(self):
        return self._url or "https://data.binance.vision/archive.zip"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class DownloadFixture:
    """Serve one archive + checksum pair from memory."""

    def __init__(self, csv_text, symbol=FIXTURE_SYMBOL, year=2026, month=10, serve_checksum=True):
        self.target = resolve(symbol, "1m", year, month)
        self.csv_text = csv_text
        self.payload = zip_bytes(csv_text, self.target.csv_filename)
        self.digest = hashlib.sha256(self.payload).hexdigest()
        self.checksum_text = f"{self.digest}  {self.target.archive_filename}\n"
        self.serve_checksum = serve_checksum
        self.archive_calls = []
        self.text_calls = []

    def fetch_archive(self, url, destination, expected_sha256=None, max_bytes=None):
        self.archive_calls.append((url, expected_sha256))
        if url != self.target.url:
            return {"status": "not_available", "url": url, "detail": "unexpected url",
                    "sha256": "", "bytes_written": 0, "attempts": 1, "http_status": 404}
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            # Mirrors the real transport: a retained archive is never rewritten.
            return {"status": "already_exists", "url": url, "destination": str(target),
                    "sha256": sha256_file(target), "bytes_written": target.stat().st_size,
                    "attempts": 1, "http_status": 200, "detail": "retained"}
        target.write_bytes(self.payload)
        return {"status": "downloaded", "url": url, "destination": str(destination),
                "sha256": self.digest, "bytes_written": len(self.payload), "attempts": 1,
                "http_status": 200, "detail": ""}

    def fetch_text(self, url, max_bytes=None):
        self.text_calls.append(url)
        if not self.serve_checksum:
            return {"status": "not_available", "url": url, "text": "",
                    "http_status": 404, "attempts": 1, "detail": "HTTP 404"}
        return {"status": "fetched", "url": url, "text": self.checksum_text,
                "http_status": 200, "attempts": 1, "detail": ""}


def fixed_client(tmp_path, fixture, now=None):
    moment = now or datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)
    return BinanceArchiveClient(
        tmp_path, fixture.fetch_archive, fixture.fetch_text, now=lambda: moment)


# ---------------------------------------------------------------- resolution
class TestArchiveResolution:
    def test_btcusdt_monthly_url(self):
        target = resolve("BTCUSDT", "1m", 2026, 10)
        assert target.url == (
            "https://data.binance.vision/data/spot/monthly/klines/"
            "BTCUSDT/1m/BTCUSDT-1m-2026-10.zip")
        assert target.checksum_url == target.url + ".CHECKSUM"
        assert target.csv_filename == "BTCUSDT-1m-2026-10.csv"
        assert target.base_asset == "BTC" and target.quote_asset == "USDT"

    def test_ethusdt_monthly_url(self):
        target = resolve("ETHUSDT", "1m", 2025, 1)
        assert target.url.endswith("/ETHUSDT/1m/ETHUSDT-1m-2025-01.zip")
        assert target.base_asset == "ETH" and target.quote_asset == "USDT"

    def test_url_host_is_official(self):
        assert ARCHIVE_HOST == "data.binance.vision"
        assert resolve("BTCUSDT", "1m", 2024, 3).url.startswith(
            "https://data.binance.vision/")

    def test_invalid_symbol_rejected(self):
        for symbol in ("BTCUSD", "XAUUSD", "ETHBTC", ""):
            with pytest.raises(UnsupportedSymbolError):
                resolve(symbol, "1m", 2026, 10)

    def test_invalid_interval_rejected(self):
        for interval in ("5m", "1h", "1M", ""):
            with pytest.raises(UnsupportedIntervalError):
                resolve("BTCUSDT", interval, 2026, 10)

    def test_month_boundary_values(self):
        target = resolve("BTCUSDT", "1m", 2026, 10)
        assert target.month_start_utc == datetime(2026, 10, 1, tzinfo=timezone.utc)
        assert target.month_end_utc == datetime(2026, 11, 1, tzinfo=timezone.utc)
        assert target.last_minute_utc == datetime(2026, 10, 31, 23, 59, tzinfo=timezone.utc)
        assert target.expected_minutes == 31 * 24 * 60

    def test_december_rolls_into_next_year(self):
        target = resolve("ETHUSDT", "1m", 2026, 12)
        assert target.month_end_utc == datetime(2027, 1, 1, tzinfo=timezone.utc)
        assert target.expected_minutes == 31 * 24 * 60

    def test_february_length(self):
        assert resolve("BTCUSDT", "1m", 2024, 2).expected_minutes == 29 * 24 * 60
        assert resolve("BTCUSDT", "1m", 2025, 2).expected_minutes == 28 * 24 * 60

    def test_invalid_month_range(self):
        with pytest.raises(ArchiveRangeError):
            iter_targets("BTCUSDT", "1m", "2026-10", "2026-08")

    def test_malformed_month(self):
        for value in ("2026-13", "26-10", "2026/10", "2026-1"):
            with pytest.raises(ArchiveRangeError):
                parse_month(value)

    def test_incomplete_month_rejected(self):
        with pytest.raises(ArchiveRangeError):
            require_complete_month(2026, 11, today=datetime(2026, 11, 28, tzinfo=timezone.utc).date())

    def test_latest_complete_month(self):
        assert latest_complete_month(datetime(2026, 11, 28, tzinfo=timezone.utc)) == (2026, 10)
        assert latest_complete_month(datetime(2026, 1, 5, tzinfo=timezone.utc)) == (2025, 12)

    def test_range_is_deterministic_and_ordered(self):
        first = iter_targets("BTCUSDT", "1m", "2025-11", "2026-02",
                             today=datetime(2026, 11, 28, tzinfo=timezone.utc).date())
        second = iter_targets("BTCUSDT", "1m", "2025-11", "2026-02",
                              today=datetime(2026, 11, 28, tzinfo=timezone.utc).date())
        assert [target.month_key for target in first] == [
            "2025-11", "2025-12", "2026-01", "2026-02"]
        assert [target.url for target in first] == [target.url for target in second]

    def test_unsupported_symbols_in_registry_are_the_two_pairs(self):
        assert set(SUPPORTED_SYMBOLS) == {"BTCUSDT", "ETHUSDT"}


# ----------------------------------------------------------------- checksums
class TestChecksumDocument:
    def test_parse_sha256sum_document(self):
        digest = "a" * 64
        assert parse_checksum_document(f"{digest}  BTCUSDT-1m-2026-10.zip\n") == {
            "BTCUSDT-1m-2026-10.zip": digest}

    def test_parse_binary_marker_form(self):
        digest = "b" * 64
        assert digest_for(f"{digest} *file.zip", "file.zip") == digest

    def test_missing_file_in_document(self):
        with pytest.raises(ChecksumDocumentError):
            digest_for(f"{'c' * 64}  other.zip", "BTCUSDT-1m-2026-10.zip")

    def test_malformed_document(self):
        for text in ("", "not a checksum", f"{'z' * 64}  file.zip", "abc  file.zip"):
            with pytest.raises(ChecksumDocumentError):
                parse_checksum_document(text)

    def test_conflicting_entries_rejected(self):
        with pytest.raises(ChecksumDocumentError):
            parse_checksum_document(f"{'a' * 64}  x.zip\n{'b' * 64}  x.zip\n")


# ---------------------------------------------------------------- downloader
class TestDownloader:
    def _download(self, tmp_path, response_factory, **kwargs):
        from tools import historical_data_download as module

        calls = {"n": 0}

        def opener(request, timeout=None):
            calls["n"] += 1
            return response_factory(calls["n"])

        sleeps = []
        result = module.download(
            "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/x.zip",
            tmp_path / "x.zip",
            opener=opener,
            sleep=sleeps.append,
            **kwargs,
        )
        return result, calls["n"], sleeps

    def test_successful_download(self, tmp_path):
        payload = b"z" * 100
        result, calls, _ = self._download(
            tmp_path, lambda n: FakeResponse(payload), expected_sha256=hashlib.sha256(payload).hexdigest())
        assert result["status"] == "downloaded"
        assert result["sha256"] == hashlib.sha256(payload).hexdigest()
        assert result["bytes_written"] == 100
        assert calls == 1
        assert (tmp_path / "x.zip").read_bytes() == payload
        assert not list(tmp_path.glob(".*partial"))

    def test_http_404_is_not_retried(self, tmp_path):
        def factory(n):
            raise urllib.error.HTTPError("https://data.binance.vision/x.zip", 404, "Not Found", {}, None)

        result, calls, sleeps = self._download(tmp_path, factory, attempts=3)
        assert result["status"] == "not_available"
        assert calls == 1
        assert sleeps == []

    def test_http_429_retries_then_succeeds(self, tmp_path):
        payload = b"q" * 10

        def factory(n):
            if n == 1:
                raise urllib.error.HTTPError(
                    "https://data.binance.vision/x.zip", 429, "Too Many Requests",
                    {"Retry-After": "0"}, None)
            return FakeResponse(payload)

        result, calls, sleeps = self._download(tmp_path, factory, attempts=3)
        assert result["status"] == "downloaded"
        assert calls == 2
        assert sleeps == [0.0]

    def test_http_500_exhausts_bounded_retries(self, tmp_path):
        def factory(n):
            raise urllib.error.HTTPError(
                "https://data.binance.vision/x.zip", 500, "Server Error", {}, None)

        result, calls, sleeps = self._download(tmp_path, factory, attempts=3)
        assert result["status"] == "failed"
        assert calls == 3
        assert len(sleeps) == 2
        assert sleeps == sorted(sleeps)

    def test_timeout_is_reported_after_retries(self, tmp_path):
        def factory(n):
            raise TimeoutError("timed out")

        result, calls, _ = self._download(tmp_path, factory, attempts=2)
        assert result["status"] == "failed"
        assert "TimeoutError" in result["detail"]
        assert calls == 2

    def test_interrupted_download_leaves_no_temporary_file(self, tmp_path):
        result, _, _ = self._download(
            tmp_path, lambda n: FakeResponse(b"x" * 5000, fail_after=10), attempts=1)
        assert result["status"] == "failed"
        assert list(tmp_path.glob("*.partial")) == []
        assert not (tmp_path / "x.zip").exists()

    def test_declared_length_mismatch_is_failure(self, tmp_path):
        result, _, _ = self._download(
            tmp_path,
            lambda n: FakeResponse(b"short", declared_length=999),
            attempts=2)
        assert result["status"] == "failed"
        assert "incomplete response" in result["detail"]

    def test_checksum_mismatch_is_not_published(self, tmp_path):
        result, _, _ = self._download(
            tmp_path, lambda n: FakeResponse(b"payload"), expected_sha256="d" * 64)
        assert result["status"] == "checksum_mismatch"
        assert not (tmp_path / "x.zip").exists()

    def test_missing_checksum_is_allowed(self, tmp_path):
        result, _, _ = self._download(tmp_path, lambda n: FakeResponse(b"payload"))
        assert result["status"] == "downloaded"
        assert result["expected_sha256"] == ""

    def test_existing_destination_is_never_overwritten(self, tmp_path):
        existing = tmp_path / "x.zip"
        existing.write_bytes(b"original")
        result, calls, _ = self._download(tmp_path, lambda n: FakeResponse(b"new"))
        assert result["status"] == "already_exists"
        assert calls == 0
        assert existing.read_bytes() == b"original"

    def test_existing_matching_destination_reports_verified_digest(self, tmp_path):
        payload = b"original"
        existing = tmp_path / "x.zip"
        existing.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        result, calls, _ = self._download(
            tmp_path, lambda n: FakeResponse(b"new"), expected_sha256=digest)
        assert result["status"] == "already_exists"
        assert result["sha256"] == digest
        assert "matches" in result["detail"]

    def test_concurrent_publication_conflict_keeps_existing_file(self, tmp_path, monkeypatch):
        from tools import historical_data_download as module

        target = tmp_path / "x.zip"

        def lose_the_race(source, destination):
            Path(destination).write_bytes(b"other process won")
            raise FileExistsError(str(destination))

        monkeypatch.setattr(module.os, "link", lose_the_race)
        result = module.download(
            "https://data.binance.vision/x.zip", target,
            opener=lambda request, timeout=None: FakeResponse(b"payload"))
        assert result["status"] == "publication_conflict"
        assert target.read_bytes() == b"other process won"
        assert list(tmp_path.glob("*.partial")) == []

    def test_redirect_to_unapproved_host_is_refused(self, tmp_path):
        def factory(n):
            return FakeResponse(b"payload", url="https://evil.example/x.zip")

        result, _, _ = self._download(tmp_path, factory)
        assert result["status"] == "refused"
        assert "unapproved host" in result["detail"]
        assert not (tmp_path / "x.zip").exists()

    def test_non_https_url_is_refused(self, tmp_path):
        from tools import historical_data_download as module

        result = module.download("http://data.binance.vision/x.zip", tmp_path / "x.zip")
        assert result["status"] == "refused"
        assert "https" in result["detail"]

    def test_unapproved_host_is_refused(self, tmp_path):
        from tools import historical_data_download as module

        result = module.download("https://mirror.example/x.zip", tmp_path / "x.zip")
        assert result["status"] == "refused"
        assert "approved archive host" in result["detail"]

    def test_size_ceiling(self, tmp_path):
        result, _, _ = self._download(
            tmp_path, lambda n: FakeResponse(b"y" * 4096), max_bytes=1024)
        assert result["status"] == "too_large"
        assert not (tmp_path / "x.zip").exists()

    def test_tls_failure_is_not_swallowed(self, tmp_path):
        def factory(n):
            raise urllib.error.URLError("SSL: CERTIFICATE_VERIFY_FAILED")

        result, _, _ = self._download(tmp_path, factory, attempts=2)
        assert result["status"] == "failed"
        assert "CERTIFICATE_VERIFY_FAILED" in result["detail"]

    def test_fetch_text_rejects_unapproved_host(self):
        from tools import historical_data_download as module

        result = module.fetch_text("https://mirror.example/file.CHECKSUM")
        assert result["status"] == "refused"


# ------------------------------------------------------------ zip extraction
class TestZipExtraction:
    def test_valid_zip(self, tmp_path):
        target = month_target()
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", target.csv_filename)
        result = extract_single_csv(archive, tmp_path / "out", target.csv_filename)
        assert result.crc_verified
        assert result.sha256 == sha256_file(tmp_path / "out" / target.csv_filename)
        assert (tmp_path / "out" / target.csv_filename).read_text() == "1,2,3\n"
        assert result.unexpected_members == ()

    def test_corrupted_zip(self, tmp_path):
        target = month_target()
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", target.csv_filename)
        payload = archive.read_bytes()
        archive.write_bytes(payload[:len(payload) // 2])
        with pytest.raises(ExtractionError):
            extract_single_csv(archive, tmp_path / "out", target.csv_filename)

    def test_crc_failure(self, tmp_path):
        target = month_target()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as handle:
            handle.writestr(target.csv_filename, "1,2,3\n")
        payload = bytearray(buffer.getvalue())
        info = zipfile.ZipFile(io.BytesIO(bytes(payload))).getinfo(target.csv_filename)
        crc_bytes = info.CRC.to_bytes(4, "little")
        index = payload.rfind(crc_bytes)
        assert index > 0
        payload[index] ^= 0xFF
        archive = tmp_path / "a.zip"
        archive.write_bytes(bytes(payload))
        with pytest.raises(ExtractionError):
            extract_single_csv(archive, tmp_path / "out", target.csv_filename)

    def test_path_traversal_rejected(self, tmp_path):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as handle:
            handle.writestr("../evil.csv", "1,2,3\n")
        archive = tmp_path / "a.zip"
        archive.write_bytes(buffer.getvalue())
        with pytest.raises(UnsafeArchiveError):
            extract_single_csv(archive, tmp_path / "out", "BTCUSDT-1m-2026-10.csv")
        assert not (tmp_path / "evil.csv").exists()

    def test_absolute_path_rejected(self, tmp_path):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as handle:
            handle.writestr("/tmp/evil.csv", "1,2,3\n")
        archive = tmp_path / "a.zip"
        archive.write_bytes(buffer.getvalue())
        with pytest.raises(UnsafeArchiveError):
            extract_single_csv(archive, tmp_path / "out", "BTCUSDT-1m-2026-10.csv")

    def test_unexpected_extension_rejected(self, tmp_path):
        target = month_target()
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", target.csv_filename,
                            extra=[("README.txt", "hello")])
        with pytest.raises(UnsafeArchiveError):
            extract_single_csv(archive, tmp_path / "out", target.csv_filename)

    def test_unexpected_csv_member_is_reported(self, tmp_path):
        target = month_target()
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", target.csv_filename,
                            extra=[("EXTRA-1m-2026-10.csv", "4,5,6\n")])
        result = extract_single_csv(archive, tmp_path / "out", target.csv_filename)
        assert result.unexpected_members == ("EXTRA-1m-2026-10.csv",)
        assert not (tmp_path / "out" / "EXTRA-1m-2026-10.csv").exists()

    def test_missing_expected_member(self, tmp_path):
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", "OTHER.csv")
        with pytest.raises(ExtractionError):
            extract_single_csv(archive, tmp_path / "out", "BTCUSDT-1m-2026-10.csv")

    def test_excessive_entry_count(self, tmp_path):
        target = month_target()
        extra = [(f"x{index}.csv", "1") for index in range(10)]
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", target.csv_filename, extra=extra)
        with pytest.raises(UnsafeArchiveError):
            extract_single_csv(archive, tmp_path / "out", target.csv_filename, max_entries=4)

    def test_excessive_uncompressed_size(self, tmp_path):
        target = month_target()
        archive = write_zip(tmp_path / "a.zip", "1" * 5000, target.csv_filename)
        with pytest.raises(UnsafeArchiveError):
            extract_single_csv(archive, tmp_path / "out", target.csv_filename,
                               max_uncompressed_bytes=1000)

    def test_excessive_compression_ratio(self, tmp_path):
        target = month_target()
        archive = write_zip(tmp_path / "a.zip", "0" * 200_000, target.csv_filename)
        with pytest.raises(UnsafeArchiveError):
            extract_single_csv(archive, tmp_path / "out", target.csv_filename,
                               max_compression_ratio=2)

    def test_existing_destination_with_same_content(self, tmp_path):
        target = month_target()
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", target.csv_filename)
        first = extract_single_csv(archive, tmp_path / "out", target.csv_filename)
        second = extract_single_csv(archive, tmp_path / "out", target.csv_filename)
        assert first.already_present is False
        assert second.already_present is True
        assert second.sha256 == first.sha256

    def test_existing_destination_with_different_content(self, tmp_path):
        target = month_target()
        out = tmp_path / "out"
        out.mkdir()
        (out / target.csv_filename).write_text("different\n")
        archive = write_zip(tmp_path / "a.zip", "1,2,3\n", target.csv_filename)
        with pytest.raises(ExtractionError):
            extract_single_csv(archive, out, target.csv_filename)
        assert (out / target.csv_filename).read_text() == "different\n"


# ------------------------------------------------------------- kline reader
class TestKlineReader:
    def _write(self, tmp_path, text):
        path = tmp_path / "klines.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_valid_rows(self, tmp_path):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        path = self._write(tmp_path, build_csv(start, 3))
        rows = list(read_kline_rows(path))
        assert len(rows) == 3
        assert rows[0].open == Decimal("100.5")
        assert rows[0].trades == 7
        assert rows[0].open_time_utc == start
        assert rows[1].open_time_utc == start + timedelta(minutes=1)

    def test_millisecond_and_microsecond_timestamps(self, tmp_path):
        moment_ms = datetime(2024, 12, 31, 23, 59, tzinfo=timezone.utc)
        moment_us = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
        text = kline_row(moment_ms) + "\n" + kline_row(moment_us, microseconds=True) + "\n"
        path = self._write(tmp_path, text)
        rows = list(read_kline_rows(path))
        assert [row.open_time_utc for row in rows] == [moment_ms, moment_us]

    def test_wrong_column_count(self, tmp_path):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        path = self._write(tmp_path, kline_row(start).rsplit(",", 1)[0] + "\n")
        with pytest.raises(KlineSchemaError):
            list(read_kline_rows(path))

    def test_invalid_timestamp(self, tmp_path):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start).split(",")
        row[0] = "not-a-number"
        with pytest.raises(KlineSchemaError):
            parse_kline_row(_parsed(1, row))

    def test_timestamp_width_rejected(self, tmp_path):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start).split(",")
        row[0] = "1727740800"  # seconds: not a documented archive unit
        with pytest.raises(KlineSchemaError):
            parse_kline_row(_parsed(1, row))

    def test_off_minute_timestamp_rejected(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc) + timedelta(seconds=30)
        row = kline_row(start).split(",")
        with pytest.raises(KlineSchemaError):
            parse_kline_row(_parsed(1, row))

    def test_invalid_decimal(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start).split(",")
        row[1] = "abc"
        with pytest.raises(KlineSchemaError):
            parse_kline_row(_parsed(1, row))

    def test_negative_volume(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start, volume="-1").split(",")
        with pytest.raises(KlineSchemaError):
            parse_kline_row(_parsed(1, row))

    def test_zero_price(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start, price="0").split(",")
        with pytest.raises(KlineSchemaError):
            parse_kline_row(_parsed(1, row))

    def test_close_time_outside_the_minute(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start, close_offset_ms=120_000).split(",")
        with pytest.raises(KlineSchemaError):
            parse_kline_row(_parsed(1, row))

    def test_header_row_is_skipped_by_position(self, tmp_path):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        header = ",".join(("open_time", "open", "high", "low", "close", "volume",
                          "close_time", "quote_volume", "trades", "taker_buy_base",
                          "taker_buy_quote", "ignore"))
        path = self._write(tmp_path, header + "\n" + build_csv(start, 1))
        scan = scan_kline_csv(path)
        assert scan.header_present is True
        assert scan.data_rows == 1
        assert scan.rows[0].row_number == 2

    def test_empty_csv_reports_no_rows(self, tmp_path):
        path = self._write(tmp_path, "")
        scan = scan_kline_csv(path)
        assert scan.data_rows == 0
        assert scan.rows == ()

    def test_malformed_rows_are_reported_not_skipped(self, tmp_path):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        bad = kline_row(start + timedelta(minutes=1), price="-5")
        path = self._write(tmp_path, build_csv(start, 1) + bad + "\n" + build_csv(
            start, 1, minutes=[2]))
        scan = scan_kline_csv(path)
        assert scan.data_rows == 3
        assert scan.rejected_count == 1
        assert scan.rejected[0][0] == 2
        assert [row.row_number for row in scan.rows] == [1, 3]

    def test_width_constant(self):
        assert KLINE_WIDTH == 12

    def test_decimal_precision_preserved(self, tmp_path):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start, price="12345.123456789012", volume="0.00000001").split(",")
        parsed = parse_kline_row(_parsed(1, row))
        assert str(parsed.open) == "12345.123456789012"
        # Decimal keeps the value exactly; the canonical writer renders it with
        # format(value, "f") so the source text is reproduced, not 1E-8.
        assert parsed.base_volume == Decimal("0.00000001")
        assert format(parsed.base_volume, "f") == "0.00000001"


def _parsed(row_number, values):
    from app.historical_data.csv_reader import ParsedRow

    return ParsedRow(row_number, tuple(values))


# ----------------------------------------------------- duplicates and gaps
class TestDuplicatesAndGaps:
    def _records(self, rows, target=None):
        target = target or month_target()
        return normalize_rows(rows, target, target.csv_filename)

    def _policy(self):
        return ValidationPolicy(as_of_utc=datetime(2026, 11, 3, tzinfo=timezone.utc))

    def _rows(self, text):
        path_rows = [line.split(",") for line in text.strip().splitlines()]
        return [parse_kline_row(_parsed(index, row)) for index, row in enumerate(path_rows, 1)]

    def test_exact_duplicate_is_dropped_once(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        text = build_csv(start, 1) + build_csv(start, 1)
        records = self._records(self._rows(text))
        outcome = validate_dataset(records, self._policy())
        assert outcome.duplicate_rows == 1
        assert len(outcome.valid) == 1

    def test_first_row_of_duplicate_run_is_kept(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        text = build_csv(start, 1) + build_csv(start, 1) + build_csv(
            start + timedelta(minutes=1), 1)
        outcome = validate_dataset(self._records(self._rows(text)), self._policy())
        assert [record.timestamp_utc for record in outcome.valid] == [
            start, start + timedelta(minutes=1)]

    def test_same_ohlc_different_volume_is_a_conflict(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        text = build_csv(start, 1) + build_csv(start, 1, volume="9.99")
        outcome = validate_dataset(self._records(self._rows(text)), self._policy())
        assert outcome.duplicate_rows == 0
        assert outcome.conflicting_duplicate_rows == 2
        assert outcome.valid == ()

    def test_same_ohlc_different_trades_is_a_conflict(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        text = build_csv(start, 1) + build_csv(start, 1, trades="99")
        outcome = validate_dataset(self._records(self._rows(text)), self._policy())
        assert outcome.conflicting_duplicate_rows == 2

    def test_same_ohlc_different_quote_volume_is_a_conflict(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        text = build_csv(start, 1) + build_csv(start, 1, quote_volume="1.0")
        outcome = validate_dataset(self._records(self._rows(text)), self._policy())
        assert outcome.conflicting_duplicate_rows == 2

    def test_aba_sequence_is_a_conflict_not_a_duplicate(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        text = (build_csv(start, 1) + build_csv(start, 1, volume="2.0")
                + build_csv(start, 1))
        outcome = validate_dataset(self._records(self._rows(text)), self._policy())
        assert outcome.duplicate_rows == 0
        assert outcome.conflicting_duplicate_rows == 3
        assert outcome.valid == ()

    def test_high_below_low_is_quarantined(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        row = kline_row(start).split(",")
        row[1], row[2], row[3], row[4] = "100", "99", "101", "100"  # high below low
        rows = [parse_kline_row(_parsed(1, row))]
        outcome = validate_dataset(self._records(rows), self._policy())
        assert outcome.invalid_ohlc_rows == 1
        assert outcome.valid == ()

    def test_missing_minutes_are_reported_within_the_observed_range(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        rows = self._rows(build_csv(start, 2, minutes=[0, 3]))
        records = self._records(rows)
        report = detect_gaps(records, calendar=CRYPTO_CALENDAR, timeframe_minutes=1)
        assert report.missing_minutes == 2
        assert report.max_gap_minutes == 2
        assert report.gaps[0].classification is GapClass.UNEXPLAINED_MISSING_DATA
        assert report.expected_closure_minutes == 0
        assert report.unverified_closure_minutes == 0

    def test_large_gap_is_one_run(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        rows = self._rows(build_csv(start, 2, minutes=[0, 500]))
        report = detect_gaps(self._records(rows), calendar=CRYPTO_CALENDAR)
        assert report.missing_intervals == 1
        assert report.max_gap_minutes == 499

    def test_utc_seconds_and_decimal_shape_survive(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        records = self._records(self._rows(build_csv(start, 1)))
        assert records[0].timestamp_utc.utcoffset() == timedelta(0)
        assert records[0].market_type is MarketType.SPOT
        assert isinstance(records[0].open, Decimal)


# ------------------------------------------------------------------ manifest
class TestManifest:
    def test_percentage_and_label_helpers(self):
        assert completeness_percentage(60, 120) == "50.0000"
        assert completeness_percentage(0, 0) == "0.0000"

    def _manifest(self, **overrides):
        payload = dict(
            provider="binance", market_type="SPOT", symbol="BTCUSDT",
            base_asset="BTC", quote_asset="USDT", timeframe="M1", year=2026, month=10,
            source_url="https://data.binance.vision/x.zip",
            checksum_url="https://data.binance.vision/x.zip.CHECKSUM",
            download_timestamp_utc=datetime(2026, 11, 3, tzinfo=timezone.utc),
            archive_filename="BTCUSDT-1m-2026-10.zip", archive_bytes=10,
            archive_sha256="a" * 64,
            official_checksum_filename="BTCUSDT-1m-2026-10.zip.CHECKSUM",
            official_checksum_value="a" * 64, official_checksum_status="VERIFIED",
            extracted_filename="BTCUSDT-1m-2026-10.csv", extracted_csv_sha256="b" * 64,
            normalized_filename="BTCUSDT-1m-2026-10.csv", normalized_sha256="c" * 64,
            provider_schema_version="v1", normalizer_version="1.0.0",
            validation_version="1.0.0", record_count=10, first_timestamp_utc=None,
            last_timestamp_utc=None, expected_minutes=44640, observed_minutes=10,
            missing_minute_count=44630, unexplained_missing_minutes=44630,
            unverified_closure_minutes=0, duplicate_count=0,
            conflicting_timestamp_count=0, invalid_row_count=0, max_gap_minutes=44630,
            completeness_percentage="0.0224", acquisition_status="VERIFIED",
        )
        payload.update(overrides)
        return AcquisitionManifest(**payload)

    def test_verified_requires_matched_checksum(self):
        with pytest.raises(Exception):
            self._manifest(official_checksum_status="UNAVAILABLE")
        with pytest.raises(Exception):
            self._manifest(official_checksum_value="d" * 64)

    def test_partial_data_is_never_labelled_complete(self):
        manifest = self._manifest()
        assert completeness_label(manifest) == "WITH_GAPS"
        assert manifest.quality_label == "WITH_GAPS"

    def test_missing_checksum_cannot_be_verified(self):
        manifest = self._manifest(
            acquisition_status="DOWNLOADED", official_checksum_status="UNAVAILABLE",
            official_checksum_value="")
        assert completeness_label(manifest) == "UNVERIFIED"

    def test_failed_month_is_failed(self):
        manifest = self._manifest(acquisition_status="NOT_AVAILABLE",
                                  official_checksum_status="UNAVAILABLE",
                                  official_checksum_value="")
        assert completeness_label(manifest) == "FAILED"

    def test_market_type_must_be_spot(self):
        with pytest.raises(Exception):
            self._manifest(market_type="EXCHANGE")

    def test_deterministic_serialization(self):
        first = json.dumps(self._manifest().to_dict(), sort_keys=True)
        second = json.dumps(self._manifest().to_dict(), sort_keys=True)
        assert first == second
        assert "BTCUSDT" in first and "USDT" in first

    def test_quality_document_reports_counts(self):
        document = quality_document(self._manifest())
        assert document["expected_m1_intervals"] == 44640
        assert document["observed_m1_intervals"] == 10
        assert document["missing_m1_intervals"] == 44630
        assert document["quality_label"] == "WITH_GAPS"


# --------------------------------------------------------------- end to end
class TestEndToEndPipeline:
    def _start(self):
        return datetime(2026, 10, 1, tzinfo=timezone.utc)

    def test_btcusdt_pipeline(self, tmp_path):
        csv_text = build_csv(self._start(), 5)
        fixture = DownloadFixture(csv_text, "BTCUSDT")
        client = fixed_client(tmp_path, fixture)
        outcome = client.acquire(fixture.target)

        assert outcome.status == "VERIFIED"
        assert outcome.manifest.record_count == 5
        assert outcome.manifest.official_checksum_status == "VERIFIED"
        assert Path(outcome.archive_path).is_file()
        assert Path(outcome.csv_path).is_file()
        assert Path(outcome.normalized_path).is_file()
        assert Path(outcome.manifest_path).is_file()
        assert Path(outcome.quality_path).is_file()
        assert fixture.archive_calls[0][1] == fixture.digest

        document = json.loads(Path(outcome.manifest_path).read_text())
        assert document["market_type"] == "SPOT"
        assert document["symbol"] == "BTCUSDT"
        assert document["quote_asset"] == "USDT"
        assert document["first_timestamp_utc"] == "2026-10-01T00:00:00Z"
        assert document["missing_minute_count"] == 44640 - 5
        assert document["completeness_percentage"] == completeness_percentage(5, 44640)

    def test_ethusdt_pipeline(self, tmp_path):
        csv_text = build_csv(self._start(), 4, price="2500.25")
        fixture = DownloadFixture(csv_text, "ETHUSDT")
        client = fixed_client(tmp_path, fixture)
        outcome = client.acquire(fixture.target)
        assert outcome.status == "VERIFIED"
        assert outcome.manifest.symbol == "ETHUSDT"
        assert outcome.manifest.base_asset == "ETH"
        assert "ETHUSDT" in outcome.normalized_path

    def test_normalized_output_is_downstream_readable(self, tmp_path):
        fixture = DownloadFixture(build_csv(self._start(), 3))
        client = fixed_client(tmp_path, fixture)
        outcome = client.acquire(fixture.target)
        records = read_canonical_csv(outcome.normalized_path)
        assert len(records) == 3
        assert records[0].symbol == "BTCUSDT"
        assert records[0].market_type is MarketType.SPOT
        assert records[0].real_volume == Decimal("1.25")
        assert records[0].quote_volume == Decimal("125.625")

    def test_partial_failure_of_one_month(self, tmp_path):
        good = DownloadFixture(build_csv(self._start(), 2), "BTCUSDT")

        class PartialHistory:
            def __init__(self):
                self.targets = iter_targets("BTCUSDT", "1m", "2026-09", "2026-10")

            def fetch_archive(self, url, destination, expected_sha256=None, max_bytes=None):
                if "2026-09" in url:
                    return {"status": "not_available", "url": url, "detail": "HTTP 404",
                            "sha256": "", "bytes_written": 0, "attempts": 1, "http_status": 404}
                return good.fetch_archive(url, destination, expected_sha256, max_bytes)

            def fetch_text(self, url, max_bytes=None):
                return good.fetch_text(url, max_bytes)

        client = BinanceArchiveClient(tmp_path, PartialHistory().fetch_archive,
                                      PartialHistory().fetch_text)
        outcomes = client.run(iter_targets("BTCUSDT", "1m", "2026-09", "2026-10"))
        assert [outcome.status for outcome in outcomes] == ["NOT_AVAILABLE", "VERIFIED"]
        assert Path(outcomes[0].manifest_path).is_file()

    def test_checksum_unavailable_is_not_verified(self, tmp_path):
        fixture = DownloadFixture(build_csv(self._start(), 2), serve_checksum=False)
        client = fixed_client(tmp_path, fixture)
        outcome = client.acquire(fixture.target)
        assert outcome.status == "DOWNLOADED"
        assert outcome.manifest.official_checksum_status == "UNAVAILABLE"
        assert outcome.manifest.quality_label == "UNVERIFIED"
        assert not outcome.ok

    def test_checksum_mismatch_fails_without_publishing(self, tmp_path):
        fixture = DownloadFixture(build_csv(self._start(), 2))
        fixture.checksum_text = f"{'e' * 64}  {fixture.target.archive_filename}\n"

        def fetch_archive(url, destination, expected_sha256=None, max_bytes=None):
            return {"status": "checksum_mismatch", "url": url, "detail": "digest differed",
                    "sha256": "f" * 64, "bytes_written": 10, "attempts": 1, "http_status": 200}

        client = BinanceArchiveClient(tmp_path, fetch_archive, fixture.fetch_text)
        outcome = client.acquire(fixture.target)
        assert outcome.status == "CHECKSUM_FAILED"
        assert outcome.manifest.official_checksum_status == "MISMATCH"
        assert not Path(fixture.target.url).exists()

    def test_unsafe_archive_is_rejected(self, tmp_path):
        target = month_target()
        fixture = DownloadFixture(build_csv(self._start(), 2))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as handle:
            handle.writestr("../escape.csv", build_csv(self._start(), 2))
        fixture.payload = buffer.getvalue()
        fixture.digest = hashlib.sha256(fixture.payload).hexdigest()
        fixture.checksum_text = f"{fixture.digest}  {target.archive_filename}\n"
        client = fixed_client(tmp_path, fixture)
        outcome = client.acquire(target)
        assert outcome.status == "EXTRACTION_FAILED"
        assert not (tmp_path / "escape.csv").exists()

    def test_rerun_does_not_overwrite_raw_archive(self, tmp_path):
        fixture = DownloadFixture(build_csv(self._start(), 3))
        client = fixed_client(tmp_path, fixture)
        first = client.acquire(fixture.target)
        archive = Path(first.archive_path)
        original = archive.read_bytes()
        stat_before = archive.stat()

        second = fixed_client(tmp_path, fixture).acquire(fixture.target)
        assert second.status == "ALREADY_VERIFIED"
        assert archive.read_bytes() == original
        assert archive.stat().st_ino == stat_before.st_ino

    def test_month_out_of_range_rows_are_refused(self, tmp_path):
        start = datetime(2026, 9, 30, 23, 58, tzinfo=timezone.utc)
        fixture = DownloadFixture(build_csv(start, 4))
        client = fixed_client(tmp_path, fixture)
        outcome = client.acquire(fixture.target)
        assert outcome.status == "VERIFIED"
        assert outcome.manifest.record_count == 2
        assert any("outside" in warning for warning in outcome.manifest.warnings)

    def test_verify_only_reproduces_digests_offline(self, tmp_path):
        fixture = DownloadFixture(build_csv(self._start(), 3))
        client = fixed_client(tmp_path, fixture)
        client.acquire(fixture.target)
        offline = BinanceArchiveClient(tmp_path, _no_network, _no_network)
        outcome = offline.acquire(fixture.target, verify_only=True)
        assert outcome.status == "ALREADY_VERIFIED"

    def test_verify_only_detects_tampering(self, tmp_path):
        fixture = DownloadFixture(build_csv(self._start(), 3))
        client = fixed_client(tmp_path, fixture)
        outcome = client.acquire(fixture.target)
        Path(outcome.normalized_path).write_text("tampered\n")
        offline = BinanceArchiveClient(tmp_path, _no_network, _no_network)
        result = offline.acquire(fixture.target, verify_only=True)
        assert result.status == "VALIDATION_FAILED"
        assert "mismatch" in result.detail


def _no_network(*args, **kwargs):
    raise AssertionError("this path must not touch the network")


# ----------------------------------------------------------------------- CLI
class TestCli:
    def test_dry_run_lists_urls_without_downloading(self, capsys):
        from tools import binance_historical_acquisition as cli

        exit_code = cli.main([
            "--symbol", "BTCUSDT", "--interval", "1m",
            "--start", "2026-09", "--end", "2026-10", "--dry-run"])
        output = capsys.readouterr().out
        assert exit_code == 0
        assert "BTCUSDT-1m-2026-09.zip" in output
        assert "BTCUSDT-1m-2026-10.zip" in output
        assert "nothing was downloaded" in output

    def test_invalid_symbol_exits_two(self, capsys):
        from tools import binance_historical_acquisition as cli

        assert cli.main(["--symbol", "BTCUSD", "--start", "2026-10",
                         "--end", "2026-10", "--dry-run"]) == 2

    def test_invalid_interval_exits_two(self):
        from tools import binance_historical_acquisition as cli

        assert cli.main(["--symbol", "BTCUSDT", "--interval", "5m",
                         "--start", "2026-10", "--end", "2026-10", "--dry-run"]) == 2

    def test_inverted_range_exits_two(self):
        from tools import binance_historical_acquisition as cli

        assert cli.main(["--symbol", "BTCUSDT", "--start", "2026-10",
                         "--end", "2026-08", "--dry-run"]) == 2
