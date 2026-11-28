#!/usr/bin/env python3
"""Acquire Binance Spot historical M1 candles for BTCUSDT and ETHUSDT.

Examples::

    python3 tools/binance_historical_acquisition.py --symbol BTCUSDT \\
        --interval 1m --start 2025-11 --end 2026-10 --dry-run

    python3 tools/binance_historical_acquisition.py --symbol BTCUSDT \\
        --interval 1m --start 2025-11 --end 2026-10

    python3 tools/binance_historical_acquisition.py --symbol BTCUSDT \\
        --interval 1m --start 2026-10 --end 2026-10 --verify-only

``--dry-run`` resolves and prints the plan without any network access.  A month
that is not ``VERIFIED``/``ALREADY_VERIFIED`` makes the command exit non-zero;
partial success is reported, never hidden.

This tool only downloads public archives.  It has no broker, no API key, no
account and no order path: APEX stays SHADOW_SIM ONLY.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.historical_data.providers.binance import (  # noqa: E402
    ArchiveRangeError,
    BinanceArchiveClient,
    BinanceProviderError,
    iter_targets,
    latest_complete_month,
    resolve,
    UnsupportedIntervalError,
    UnsupportedSymbolError,
    coverage_for,
    write_json,
)
from tools.historical_data_download import (  # noqa: E402
    DEFAULT_MAX_BYTES,
    DEFAULT_TIMEOUT_SECONDS,
    download,
    fetch_text,
)

PREFERRED_MONTHS = 24
MINIMUM_MONTHS = 12


def _shift_months(year, month, delta):
    index = (year * 12 + (month - 1)) + delta
    return index // 12, index % 12 + 1


def _default_range(today=None):
    year, month = latest_complete_month(today)
    start_year, start_month = _shift_months(year, month, -(PREFERRED_MONTHS - 1))
    return f"{start_year:04d}-{start_month:02d}", f"{year:04d}-{month:02d}"


def build_parser():
    parser = argparse.ArgumentParser(
        description="Acquire Binance Spot M1 monthly kline archives without mutating them.")
    parser.add_argument("--symbol", required=True,
                        help="Binance Spot symbol: BTCUSDT or ETHUSDT")
    parser.add_argument("--interval", default="1m", help="kline interval; only 1m is supported")
    parser.add_argument("--start", default=None,
                        help="first month, YYYY-MM (default: 24 months back)")
    parser.add_argument("--end", default=None,
                        help="last month, YYYY-MM (default: latest complete UTC month)")
    parser.add_argument("--dry-run", action="store_true",
                        help="resolve and print the plan without downloading anything")
    parser.add_argument("--verify-only", action="store_true",
                        help="re-verify already acquired months from disk; makes no network call")
    parser.add_argument("--output-dir", default=None,
                        help="root directory for raw/normalized/manifests/reports")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES,
                        help="per-archive download ceiling in bytes")
    parser.add_argument("--attempts", type=int, default=3,
                        help="bounded retry count for transient transport failures")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS,
                        help="per-request socket timeout in seconds")
    parser.add_argument("--json", default=None,
                        help="optional path for a machine-readable run summary")
    return parser


def main(argv=None):
    parser = build_parser()
    arguments = parser.parse_args(argv)
    now = datetime.now(timezone.utc)

    start = arguments.start
    end = arguments.end
    default_start, default_end = _default_range()
    if end is None:
        end = default_end
    if start is None:
        start = default_start

    try:
        targets = iter_targets(arguments.symbol, arguments.interval, start, end)
        if len(targets) < MINIMUM_MONTHS:
            print(f"note: {len(targets)} month(s) requested; the stage target is at least "
                  f"{MINIMUM_MONTHS} (24 preferred)", file=sys.stderr)
    except (UnsupportedSymbolError, UnsupportedIntervalError, ArchiveRangeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(f"provider: binance (SPOT)  symbol: {arguments.symbol}  interval: {arguments.interval}")
    print(f"months: {start} .. {end}  ({len(targets)} archive(s))")

    if arguments.dry_run:
        for target in targets:
            print(f"  {target.month_key}  AVAILABLE?  {target.url}")
            print(f"             checksum  {target.checksum_url}")
            print(f"             expected_minutes={target.expected_minutes} "
                  f"first={target.month_start_utc.isoformat()} "
                  f"last={target.last_minute_utc.isoformat()}")
        print("dry run: nothing was downloaded")
        return 0

    root = Path(arguments.output_dir) if arguments.output_dir else (
        Path(__file__).resolve().parents[1] / "data" / "historical")

    client = BinanceArchiveClient(
        root,
        archive_fetcher=lambda url, destination, expected_sha256=None, max_bytes=None: download(
            url, destination, expected_sha256=expected_sha256,
            attempts=arguments.attempts, timeout=arguments.timeout,
            max_bytes=max_bytes or arguments.max_bytes),
        text_fetcher=lambda url, max_bytes=64 * 1024: fetch_text(
            url, max_bytes=max_bytes, attempts=arguments.attempts,
            timeout=arguments.timeout),
        max_bytes=arguments.max_bytes,
    )

    def report(outcome):
        manifest = outcome.manifest
        if manifest is None:
            print(f"  {outcome.target.month_key}  {outcome.status}  {outcome.detail}")
            return
        print(f"  {outcome.target.month_key}  {outcome.status:<16} "
              f"records={manifest.record_count:<7} missing={manifest.missing_minute_count:<5} "
              f"completeness={manifest.completeness_percentage}% "
              f"checksum={manifest.official_checksum_status} "
              f"quality={manifest.quality_label}")
        if outcome.detail:
            print(f"          {outcome.detail}")

    outcomes = client.run(targets, verify_only=arguments.verify_only, progress=report)

    coverage = coverage_for(outcomes, arguments.symbol, arguments.interval, start, end, now)
    coverage_path = write_json(
        coverage,
        client.reports_dir() /
        f"{arguments.symbol}-{arguments.interval}-coverage-{start}_{end}.json")

    verified = sum(1 for outcome in outcomes if outcome.ok)
    failed = len(outcomes) - verified
    print(f"verified: {verified}/{len(outcomes)}  failed_or_unavailable: {failed}")
    print(f"coverage report: {coverage_path}")
    print(f"manifests: {client.manifests_dir()}")

    if arguments.json:
        write_json({
            "run_timestamp_utc": now.isoformat().replace("+00:00", "Z"),
            "symbol": arguments.symbol,
            "interval": arguments.interval,
            "start": start,
            "end": end,
            "months_requested": len(outcomes),
            "months_verified": verified,
            "months_failed": failed,
            "outcomes": [outcome.to_dict() for outcome in outcomes],
        }, arguments.json)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
