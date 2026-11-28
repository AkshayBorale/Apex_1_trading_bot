"""Regression tests for the offline historical data pipeline.

These tests never touch the network.  They pin the behaviours that keep a
dataset honest: digest verification, atomic manifest emission, explicit
calendar classification, incomplete-window exclusion and source-row lineage.
"""
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.historical_data.aggregation import aggregate_m1_to_m5
from app.historical_data.checksums import (
    manifest_path,
    manifest_sha256,
    normalize_digest,
    read_manifest,
    sha256_bytes,
    sha256_file,
    verify_manifest_file,
    verify_sha256,
    write_manifest,
)
from app.historical_data.csv_reader import (
    decode_dukascopy_bi5,
    parse_binance_open_time,
    parse_histdata_timestamp,
    parse_volume_int,
    read_binance_rows,
    read_histdata_rows,
)
from app.historical_data.enums import (
    AcceptanceStatus,
    CandleQuality,
    DatasetStatus,
    MarketType,
    PriceBasis,
    Timeframe,
    VolumeType,
)
from app.historical_data.exceptions import ChecksumMismatch, ManifestError
from app.historical_data.gap_detector import detect_gaps
from app.historical_data.market_calendar import (
    GOLD_CFD_CALENDAR,
    calendar_for,
    iter_expected_minutes,
)
from app.historical_data.models import CandleRecord, DatasetManifest
from app.historical_data.timezone import EST_NO_DST, UTC, get_timezone, to_utc
from app.historical_data.validation import (
    ValidationPolicy,
    validate_dataset,
    validate_volume,
)

UTC_START = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)


def candle(minute, price="2000.00", *, symbol="XAUUSD", quality=CandleQuality.VALID,
           tick_volume=None, real_volume=None):
    moment = UTC_START + timedelta(minutes=minute)
    return CandleRecord(
        symbol=symbol,
        source_symbol=symbol,
        provider="HistData",
        market_type=MarketType.CFD,
        timeframe=Timeframe.M1,
        timestamp_utc=moment,
        open=Decimal(price),
        high=Decimal(price) + Decimal("1.00"),
        low=Decimal(price) - Decimal("1.00"),
        close=Decimal(price),
        source_file="raw.csv",
        source_row=minute + 2,
        quality_status=quality,
        tick_volume=tick_volume,
        real_volume=real_volume,
    )


# ---------------------------------------------------------------- checksums

def test_sha256_bytes_is_lowercase_hex():
    digest = sha256_bytes(b"apex")
    assert len(digest) == 64
    assert digest == digest.lower()
    assert digest == sha256_bytes(b"apex")


def test_sha256_file_matches_bytes(tmp_path):
    payload = b"row;data\n" * 10
    target = tmp_path / "raw.csv"
    target.write_bytes(payload)
    assert sha256_file(target) == sha256_bytes(payload)


def test_sha256_file_rejects_empty(tmp_path):
    target = tmp_path / "empty.csv"
    target.write_bytes(b"")
    with pytest.raises(ChecksumMismatch):
        sha256_file(target)


def test_normalize_digest_accepts_prefixed_and_uppercase():
    raw = "ABCDEF" + "0" * 58
    assert normalize_digest(raw) == raw.lower()
    assert normalize_digest("sha256:" + raw.lower()) == raw.lower()


def test_normalize_digest_rejects_short():
    with pytest.raises(ChecksumMismatch):
        normalize_digest("abc")


def test_verify_sha256_accepts_match(tmp_path):
    payload = b"verified"
    target = tmp_path / "f.bin"
    target.write_bytes(payload)
    assert verify_sha256(target, sha256_bytes(payload)) == sha256_bytes(payload)


def test_verify_sha256_rejects_mismatch(tmp_path):
    target = tmp_path / "f.bin"
    target.write_bytes(b"actual")
    with pytest.raises(ChecksumMismatch):
        verify_sha256(target, "0" * 64)


# ---------------------------------------------------------------- manifest

def _manifest(dataset_id="xauusd-m1-202609", raw_sha=None, norm_sha=None):
    return DatasetManifest(
        dataset_id=dataset_id,
        symbol="XAUUSD",
        source_symbol="XAUUSD",
        provider="HistData",
        market_type=MarketType.CFD,
        timeframe=Timeframe.M1,
        start_time_utc=UTC_START,
        end_time_utc=UTC_START + timedelta(hours=1),
        timezone_source="EST_NO_DST",
        download_date_utc=UTC_START,
        source_url="https://example.invalid/xauusd.zip",
        license="Public domain",
        raw_filename="raw.csv",
        raw_sha256=raw_sha or "a" * 64,
        normalized_filename="normalized.csv",
        normalized_sha256=norm_sha or "b" * 64,
        total_rows=10,
        valid_rows=10,
        rejected_rows=0,
        duplicate_rows=0,
        missing_intervals=0,
        spread_available=False,
        volume_type=VolumeType.REAL,
        validation_status=DatasetStatus.VALIDATED,
        acceptance_status=AcceptanceStatus.VALIDATED_FOR_RESEARCH,
    )


def test_manifest_roundtrip_is_canonical(tmp_path):
    manifest = _manifest()
    target = write_manifest(manifest, tmp_path)
    assert target == manifest_path(tmp_path, manifest.dataset_id)
    document = read_manifest(target)
    assert document["dataset_id"] == manifest.dataset_id
    assert document["market_type"] == "CFD"
    assert document["timeframe"] == "M1"
    # Rewriting the same manifest must be byte-identical.
    first = target.read_bytes()
    write_manifest(manifest, tmp_path)
    assert target.read_bytes() == first


def test_manifest_sha256_is_stable(tmp_path):
    target = write_manifest(_manifest(), tmp_path)
    assert manifest_sha256(target) == manifest_sha256(target)


def test_verify_manifest_file_detects_tampering(tmp_path):
    raw = b"raw,data\n"
    normalized = b"normalized,data\n"
    (tmp_path / "raw.csv").write_bytes(raw)
    (tmp_path / "normalized.csv").write_bytes(normalized)
    manifest = _manifest(raw_sha=sha256_bytes(raw), norm_sha=sha256_bytes(normalized))
    assert verify_manifest_file(manifest, tmp_path) == ("raw.csv", "normalized.csv")
    (tmp_path / "raw.csv").write_bytes(b"tampered\n")
    with pytest.raises(ChecksumMismatch):
        verify_manifest_file(manifest, tmp_path)


def test_verify_manifest_file_requires_files(tmp_path):
    with pytest.raises(ManifestError):
        verify_manifest_file(_manifest(), tmp_path)


# ---------------------------------------------------------------- calendars

def test_continuous_calendar_has_no_gaps():
    calendar = calendar_for("BTCUSD")
    saturday = datetime(2026, 9, 5, 12, 0, tzinfo=timezone.utc)
    assert calendar.is_expected(saturday) is True


def test_gold_calendar_closes_for_the_weekend():
    saturday = datetime(2026, 9, 5, 12, 0, tzinfo=timezone.utc)
    assert GOLD_CFD_CALENDAR.is_expected(saturday) is False
    sunday_open = datetime(2026, 9, 6, 23, 0, tzinfo=timezone.utc)
    assert GOLD_CFD_CALENDAR.is_expected(sunday_open) is True


def test_unknown_symbol_has_no_calendar():
    with pytest.raises(Exception):
        calendar_for("NOPE")


def test_iter_expected_minutes_skips_weekend():
    start = datetime(2026, 9, 5, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 9, 5, 0, 5, tzinfo=timezone.utc)
    assert list(iter_expected_minutes(GOLD_CFD_CALENDAR, start, end)) == []


# ---------------------------------------------------------------- gaps

def test_gap_detector_reports_unexplained_missing_minutes():
    candles = [candle(0), candle(1), candle(4)]
    report = detect_gaps(candles, calendar=calendar_for("BTCUSD"))
    assert report.missing_minutes == 2
    assert report.gaps[0].start_utc == UTC_START + timedelta(minutes=2)


def test_gap_detector_classifies_weekend_as_expected_closure():
    # 21:59 is the last minute the session is open on Friday; 22:00 starts the
    # daily break and the weekend.  Observing 21:59 means the following gap is
    # entirely scheduled closure.
    friday = datetime(2026, 9, 4, 21, 59, tzinfo=timezone.utc)
    sunday_open = datetime(2026, 9, 6, 22, 0, tzinfo=timezone.utc)
    first = candle(0)
    object.__setattr__(first, "timestamp_utc", friday)
    last = candle(0)
    object.__setattr__(last, "timestamp_utc", sunday_open)
    report = detect_gaps([first, last], calendar=GOLD_CFD_CALENDAR)
    assert report.missing_minutes > 0
    # Every absent minute between Friday's close and Sunday's open is a
    # scheduled closure, so none may be reported as unexplained.
    assert all(gap.classification.value != "UNEXPLAINED_MISSING_DATA" for gap in report.gaps)
    assert report.unexplained_missing_minutes == 0


# ---------------------------------------------------------------- aggregation

def test_aggregation_marks_incomplete_window():
    candles = [candle(index) for index in range(4)]  # 4 of 5 minutes
    result = aggregate_m1_to_m5(candles)
    assert len(result.support) == 1
    assert result.support[0].complete is False


def test_aggregation_completes_full_window():
    candles = [candle(index) for index in range(5)]
    result = aggregate_m1_to_m5(candles)
    assert len(result.support) == 1
    support = result.support[0]
    assert support.complete is True
    assert len(support.lineage_timestamps) == 5


# ---------------------------------------------------------------- readers

def test_read_histdata_rows_preserves_row_numbers(tmp_path):
    target = tmp_path / "hist.csv"
    target.write_text(
        "20260901 000000;2000.00;2001.00;1999.00;2000.50;0\n"
        "20260901 000100;2000.50;2001.50;2000.00;2001.00;0\n",
        encoding="utf-8",
    )
    rows = list(read_histdata_rows(target))
    # Physical one-based line numbers: the first data row is line 1 here.
    assert [row.row_number for row in rows] == [1, 2]
    assert rows[0].field(0, "datetime") == "20260901 000000"


def test_read_binance_rows_skips_header(tmp_path):
    target = tmp_path / "klines.csv"
    target.write_text(
        "open_time,open,high,low,close,volume,close_time,quote_volume,trades,"
        "taker_buy_base,taker_buy_quote,ignore\n"
        "1756684800000000,100,101,99,100.5,10,1756684859999999,1000,5,4,400,0\n",
        encoding="utf-8",
    )
    rows = list(read_binance_rows(target))
    assert len(rows) == 1
    # The header is physical line 1, so the data row is physical line 2.
    assert rows[0].row_number == 2


def test_parse_histdata_timestamp_requires_minute_precision():
    parsed = parse_histdata_timestamp("20260901 000000")
    assert parsed == datetime(2026, 9, 1, 0, 0)
    with pytest.raises(Exception):
        parse_histdata_timestamp("2026-09-01 00:00:00")


def test_parse_binance_open_time_requires_whole_minute():
    micros = int(datetime(2026, 9, 1, tzinfo=timezone.utc).timestamp() * 1_000_000)
    assert parse_binance_open_time(str(micros)) == datetime(2026, 9, 1, tzinfo=timezone.utc)
    with pytest.raises(Exception):
        parse_binance_open_time(str(micros + 1))


def test_parse_volume_int_rejects_fraction():
    assert parse_volume_int("12") == 12
    with pytest.raises(Exception):
        parse_volume_int("1.5")


def test_decode_dukascopy_bi5_roundtrip():
    import lzma
    import struct
    raw = struct.pack(">3i2f", 0, 2000000, 1999000, 1.5, 2.5)
    payload = lzma.compress(raw, format=lzma.FORMAT_ALONE)
    ticks = decode_dukascopy_bi5(payload, UTC_START)
    assert len(ticks) == 1
    assert ticks[0].ask == Decimal("2000.000")
    assert ticks[0].bid == Decimal("1999.000")


# ---------------------------------------------------------------- timezone

def test_to_utc_applies_documented_offset():
    naive = datetime(2026, 9, 1, 0, 0)
    assert to_utc(naive, EST_NO_DST) == datetime(2026, 9, 1, 5, 0, tzinfo=timezone.utc)
    assert to_utc(naive, UTC) == datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)


def test_get_timezone_rejects_unknown():
    assert get_timezone("UTC") is UTC
    with pytest.raises(Exception):
        get_timezone("MARS")


# ---------------------------------------------------------------- validation

def test_volume_allows_both_definitions_present():
    record = candle(0, tick_volume=10, real_volume=Decimal("1.5"))
    assert validate_volume(record) == ()


def test_validation_quarantines_invalid_ohlc():
    record = candle(0)
    object.__setattr__(record, "high", Decimal("1990.00"))
    policy = ValidationPolicy(as_of_utc=UTC_START + timedelta(days=1))
    outcome = validate_dataset([record], policy)
    assert outcome.total_rows == 1
    assert len(outcome.valid) == 0
