#!/usr/bin/env python3
"""Independently verify acquired Binance Spot artifacts against their manifests.

This tool deliberately imports nothing from ``app``.  It re-derives every value
from the bytes on disk so that a manifest cannot vouch for itself:

* archive SHA-256 vs the manifest and vs the provider's published CHECKSUM value
* ZIP CRC integrity
* extracted CSV SHA-256, line count, first/last open time
* normalized CSV SHA-256 and data-row count
* quality report presence and agreement with the manifest

Network access is never used.  A manifest that claims ``VERIFIED`` without a
matched provider checksum is reported as a failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

DATA_ROOT = Path("data/historical")

VERIFIED_STATUSES = {"VERIFIED", "ALREADY_VERIFIED"}
FAILURES: list[str] = []


def _check(condition: bool, message: str) -> None:
    if not condition:
        FAILURES.append(message)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _epoch_to_iso(text: str) -> str:
    """Convert a Binance epoch cell (ms or us) to an ISO-8601 UTC string."""
    value = int(text)
    digits = len(str(value))
    if digits == 16:
        seconds, micros = divmod(value, 1_000_000)
    elif digits == 13:
        seconds, millis = divmod(value, 1_000)
        micros = millis * 1_000
    else:  # pragma: no cover - defensive
        raise ValueError(f"unsupported epoch width: {text!r}")
    moment = datetime.fromtimestamp(seconds, tz=timezone.utc).replace(microsecond=micros)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def verify_manifest(manifest_path: Path, data_root: Path | None = None) -> dict:
    root = data_root or DATA_ROOT
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    symbol = manifest["symbol"]
    year = manifest["year"]
    month = manifest["month"]
    month_key = manifest["month_key"]
    claimed = manifest["acquisition_status"]

    raw_zip = (root / "raw" / "binance" / "spot" / symbol / "1m"
               / f"{year:04d}" / f"{month:02d}" / manifest["archive_filename"])
    normalized = (root / "normalized" / "binance" / "spot" / symbol / "1m"
                  / manifest["normalized_filename"])
    quality = (root / "reports" / "binance"
               / f"{symbol}-1m-{month_key}.quality.json")

    _check(raw_zip.is_file(), f"{month_key} {symbol}: raw archive missing")
    _check(normalized.is_file(), f"{month_key} {symbol}: normalized CSV missing")
    _check(quality.is_file(), f"{month_key} {symbol}: quality report missing")
    if not (raw_zip.is_file() and normalized.is_file() and quality.is_file()):
        return manifest

    archive_digest = _sha256(raw_zip)
    _check(archive_digest == manifest["archive_sha256"],
           f"{month_key} {symbol}: archive SHA-256 mismatch")
    _check(raw_zip.stat().st_size == manifest["archive_bytes"],
           f"{month_key} {symbol}: archive byte size mismatch")
    if claimed in VERIFIED_STATUSES:
        _check(manifest["official_checksum_status"] == "VERIFIED",
               f"{month_key} {symbol}: VERIFIED without a matched provider checksum")
        _check(archive_digest == manifest["official_checksum_value"],
               f"{month_key} {symbol}: archive digest differs from provider checksum")

    with zipfile.ZipFile(raw_zip) as archive:
        _check(archive.testzip() is None, f"{month_key} {symbol}: ZIP CRC failure")
        members = archive.namelist()
        _check(members == [manifest["extracted_filename"]],
               f"{month_key} {symbol}: unexpected ZIP members {members}")
        member = archive.read(manifest["extracted_filename"])

    _check(hashlib.sha256(member).hexdigest() == manifest["extracted_csv_sha256"],
           f"{month_key} {symbol}: extracted CSV SHA-256 mismatch")
    lines = [line for line in member.decode("utf-8").splitlines() if line.strip()]
    _check(len(lines) == manifest["record_count"],
           f"{month_key} {symbol}: CSV line count {len(lines)} != "
           f"record_count {manifest['record_count']}")
    if lines:
        _check(_epoch_to_iso(lines[0].split(",")[0]) == manifest["first_timestamp_utc"],
               f"{month_key} {symbol}: first timestamp mismatch")
        _check(_epoch_to_iso(lines[-1].split(",")[0]) == manifest["last_timestamp_utc"],
               f"{month_key} {symbol}: last timestamp mismatch")

    _check(_sha256(normalized) == manifest["normalized_sha256"],
           f"{month_key} {symbol}: normalized SHA-256 mismatch")
    with normalized.open(encoding="utf-8") as handle:
        header = handle.readline()
        rows = sum(1 for line in handle if line.strip())
    _check(header.startswith("symbol,source_symbol,provider,market_type,timeframe"),
           f"{month_key} {symbol}: unexpected normalized header")
    _check(rows == manifest["record_count"],
           f"{month_key} {symbol}: normalized rows {rows} != "
           f"record_count {manifest['record_count']}")

    report = json.loads(quality.read_text(encoding="utf-8"))
    _check(report["observed_m1_intervals"] == manifest["observed_minutes"],
           f"{month_key} {symbol}: quality observed minutes mismatch")
    _check(report["source_archive_verification_status"] == manifest["official_checksum_status"],
           f"{month_key} {symbol}: quality checksum status mismatch")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Independently verify Binance Spot acquisition artifacts.")
    parser.add_argument("--data-root", default=str(DATA_ROOT))
    parser.add_argument("--symbol", action="append", default=None,
                        help="limit to one symbol (repeatable)")
    args = parser.parse_args(argv)

    data_root = Path(args.data_root)
    manifest_dir = data_root / "manifests" / "binance"
    manifests = sorted(manifest_dir.glob("*.manifest.json"))
    if args.symbol:
        wanted = set(args.symbol)
        manifests = [path for path in manifests if path.name.split("-1m-")[0] in wanted]
    if not manifests:
        print("no manifests found", file=sys.stderr)
        return 2

    totals: dict[str, dict] = {}
    for path in manifests:
        manifest = verify_manifest(path, data_root)
        bucket = totals.setdefault(manifest["symbol"], {
            "months": 0, "candles": 0,
            "first": manifest["first_timestamp_utc"],
            "last": manifest["last_timestamp_utc"],
            "missing": 0,
        })
        bucket["months"] += 1
        bucket["candles"] += manifest["record_count"]
        bucket["missing"] += manifest["missing_minute_count"]
        if manifest["first_timestamp_utc"] < bucket["first"]:
            bucket["first"] = manifest["first_timestamp_utc"]
        if manifest["last_timestamp_utc"] > bucket["last"]:
            bucket["last"] = manifest["last_timestamp_utc"]

    for symbol, bucket in sorted(totals.items()):
        print(f"{symbol}: months={bucket['months']} candles={bucket['candles']} "
              f"first={bucket['first']} last={bucket['last']} "
              f"missing_minutes={bucket['missing']}")

    if FAILURES:
        print(f"\nVERIFICATION FAILED ({len(FAILURES)} issue(s))", file=sys.stderr)
        for failure in FAILURES:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print(f"\nVERIFICATION PASS: {len(manifests)} manifest(s) reproduced from disk")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
