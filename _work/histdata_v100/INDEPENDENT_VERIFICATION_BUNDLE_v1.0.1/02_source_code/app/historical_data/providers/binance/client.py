"""Orchestration of one Binance Spot monthly archive acquisition.

The client is deliberately transport-free: archive and text fetching are
injected callables, so the whole pipeline can be driven from mocked responses in
tests and from the hardened HTTPS transport in ``tools/`` in production.

One month is one unit of work with an explicit terminal status.  A month is
never skipped silently: a provider 404, a transport failure, a checksum
mismatch, an unsafe archive and a validation failure each produce a different
status, a written manifest and a written quality report.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ...checksums import sha256_file
from ...enums import DatasetStatus
from ...gap_detector import detect_gaps
from ...market_calendar import CRYPTO_CALENDAR
from ...validation import ValidationPolicy, validate_dataset
from . import manifest as manifest_module
from .archive_resolver import ArchiveTarget
from .checksum import (
    STATUS_MISMATCH,
    STATUS_UNAVAILABLE,
    STATUS_UNPARSABLE,
    parse_checksum_document,
    verify_file,
)
from .exceptions import BinanceProviderError, ChecksumDocumentError, ExtractionError, UnsafeArchiveError
from .kline_reader import scan_kline_csv
from .manifest import (
    AcquisitionManifest,
    STATUS_ALREADY_VERIFIED,
    STATUS_CHECKSUM_FAILED,
    STATUS_DOWNLOAD_FAILED,
    STATUS_DOWNLOADED,
    STATUS_EXTRACTION_FAILED,
    STATUS_NOT_AVAILABLE,
    STATUS_VALIDATION_FAILED,
    STATUS_VERIFIED,
    completeness_percentage,
)
from .normalizer import normalize_rows, write_canonical_csv
from .zip_extractor import extract_single_csv

DEFAULT_MAX_BYTES = 512 * 1024 * 1024


@dataclass(frozen=True)
class AcquisitionOutcome:
    """What happened to one requested month, with every artefact path."""

    target: ArchiveTarget
    status: str
    detail: str = ""
    manifest: object = None
    archive_path: str = ""
    csv_path: str = ""
    normalized_path: str = ""
    manifest_path: str = ""
    quality_path: str = ""

    @property
    def ok(self):
        return self.status in (STATUS_VERIFIED, STATUS_ALREADY_VERIFIED)

    def to_dict(self):
        return {
            "symbol": self.target.symbol,
            "month": self.target.month_key,
            "status": self.status,
            "detail": self.detail,
            "source_url": self.target.url,
            "archive_path": self.archive_path,
            "csv_path": self.csv_path,
            "normalized_path": self.normalized_path,
            "manifest_path": self.manifest_path,
            "quality_path": self.quality_path,
            "record_count": 0 if self.manifest is None else self.manifest.record_count,
            "missing_minute_count": (
                0 if self.manifest is None else self.manifest.missing_minute_count),
        }


class BinanceArchiveClient:
    """Acquire, verify, normalize and report one month at a time."""

    def __init__(
        self,
        root,
        archive_fetcher,
        text_fetcher,
        max_bytes=DEFAULT_MAX_BYTES,
        now=None,
    ):
        if not callable(archive_fetcher) or not callable(text_fetcher):
            raise BinanceProviderError("archive_fetcher and text_fetcher must be callable")
        self.root = Path(root)
        self._archive_fetcher = archive_fetcher
        self._text_fetcher = text_fetcher
        self.max_bytes = max_bytes
        self._now = now or (lambda: datetime.now(timezone.utc))

    # ---------------------------------------------------------------- layout
    def raw_dir(self, target):
        return (self.root / "raw" / "binance" / "spot" / target.symbol / "1m"
                / f"{target.year:04d}" / f"{target.month:02d}")

    def normalized_dir(self, target):
        return self.root / "normalized" / "binance" / "spot" / target.symbol / target.interval

    def manifests_dir(self):
        return self.root / "manifests" / "binance"

    def reports_dir(self):
        return self.root / "reports" / "binance"

    def archive_path(self, target):
        return self.raw_dir(target) / target.archive_filename

    def csv_path(self, target):
        return self.raw_dir(target) / target.csv_filename

    def normalized_path(self, target):
        return self.normalized_dir(target) / target.csv_filename

    def manifest_path(self, target):
        return self.manifests_dir() / f"{target.symbol}-{target.interval}-{target.month_key}.manifest.json"

    def quality_path(self, target):
        return self.reports_dir() / f"{target.symbol}-{target.interval}-{target.month_key}.quality.json"

    # ------------------------------------------------------------- acquiring
    def acquire(self, target, verify_only=False):
        """Acquire one month; never raises for an expected data failure."""
        if not isinstance(target, ArchiveTarget):
            raise BinanceProviderError("acquire expects an ArchiveTarget")
        if verify_only:
            return self.verify_existing(target)

        timestamp = self._now().astimezone(timezone.utc)
        checksum_text = ""
        checksum_status = STATUS_UNAVAILABLE
        checksum_detail = ""
        published_digest = ""
        checksum_filename = target.checksum_filename

        # 1. The provider's own digest, when it is reachable.  A checksum that
        #    cannot be fetched does not block the acquisition, but it does stop
        #    the month from ever being labelled VERIFIED.
        document = self._text_fetcher(target.checksum_url, max_bytes=64 * 1024)
        if document.get("status") == "fetched":
            checksum_text = document.get("text") or ""
            try:
                entries = parse_checksum_document(checksum_text)
                checksum_filename = (
                    target.archive_filename if target.archive_filename in entries
                    else next(iter(entries)))
                published_digest = entries.get(target.archive_filename, "")
                if not published_digest:
                    raise ChecksumDocumentError(
                        f"checksum document does not cover {target.archive_filename!r}")
                checksum_status = STATUS_UNAVAILABLE
                checksum_detail = "the archive was not verified because acquisition stopped earlier"
            except ChecksumDocumentError as error:
                checksum_status = STATUS_UNPARSABLE
                checksum_detail = str(error)
        elif document.get("status") == "not_available":
            checksum_detail = "provider checksum document is not published (HTTP 404)"
        else:
            checksum_detail = document.get("detail") or "checksum document could not be fetched"

        # 2. Download without ever overwriting a retained archive.
        archive = self.archive_path(target)
        fetched = self._archive_fetcher(
            target.url, archive, expected_sha256=published_digest or None, max_bytes=self.max_bytes)
        fetch_status = fetched.get("status", "failed")

        if fetch_status == "not_available":
            return self._finish(
                target, STATUS_NOT_AVAILABLE,
                "provider returned 404: the archive is not published",
                timestamp, checksum_status=checksum_status,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha="", archive_bytes=0,
                detail_extra=checksum_detail)
        if fetch_status in ("failed", "too_large", "refused"):
            return self._finish(
                target, STATUS_DOWNLOAD_FAILED,
                f"download {fetch_status}: {fetched.get('detail', '')}".strip(),
                timestamp, checksum_status=checksum_status,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha="", archive_bytes=0, detail_extra=checksum_detail)
        if fetch_status == "checksum_mismatch":
            return self._finish(
                target, STATUS_CHECKSUM_FAILED,
                "downloaded bytes did not match the published digest; nothing was published",
                timestamp, checksum_status=STATUS_MISMATCH,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha=fetched.get("sha256", ""), archive_bytes=fetched.get("bytes_written", 0))

        # 3. The archive is on disk (fresh or already present).  Recompute its
        #    digest from the bytes rather than trusting the transport.
        archive_sha = sha256_file(archive)
        archive_bytes = archive.stat().st_size
        if fetch_status in ("already_exists", "publication_conflict"):
            if published_digest and archive_sha != published_digest:
                return self._finish(
                    target, STATUS_CHECKSUM_FAILED,
                    "a retained archive differs from the published digest; it was not overwritten",
                    timestamp, checksum_status=STATUS_MISMATCH,
                    checksum_value=published_digest, checksum_filename=checksum_filename,
                    archive_sha=archive_sha, archive_bytes=archive_bytes)

        # 4. Official checksum, compared locally.
        verdict = (verify_file(archive, published_digest, filename=target.archive_filename)
                   if published_digest else None)
        if verdict is None:
            checksum_status = checksum_status if checksum_status in (
                STATUS_UNAVAILABLE, STATUS_UNPARSABLE) else STATUS_UNAVAILABLE
        else:
            checksum_status = verdict.status
            checksum_detail = verdict.detail
        if checksum_status == STATUS_MISMATCH:
            return self._finish(
                target, STATUS_CHECKSUM_FAILED,
                "archive digest does not match the published checksum",
                timestamp, checksum_status=STATUS_MISMATCH,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha=archive_sha, archive_bytes=archive_bytes)

        # A month can only be called VERIFIED when the published digest was
        # actually compared and matched.  Without it the most it can honestly
        # claim is that the bytes were downloaded and retained.
        if checksum_status == STATUS_VERIFIED:
            verification_status = (
                STATUS_ALREADY_VERIFIED
                if fetch_status in ("already_exists", "publication_conflict")
                else STATUS_VERIFIED)
        else:
            verification_status = STATUS_DOWNLOADED

        # 5. Safe extraction.  The raw CSV is never overwritten.
        try:
            extraction = extract_single_csv(archive, self.raw_dir(target), target.csv_filename)
        except (UnsafeArchiveError, ExtractionError) as error:
            return self._finish(
                target, STATUS_EXTRACTION_FAILED, str(error),
                timestamp, checksum_status=checksum_status,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha=archive_sha, archive_bytes=archive_bytes)

        # 6. Parse, validate, normalize, gap-check.
        try:
            scan = scan_kline_csv(extraction.csv_path)
        except Exception as error:  # a structurally unreadable CSV is a validation failure
            return self._finish(
                target, STATUS_VALIDATION_FAILED, f"CSV reader failed: {error}",
                timestamp, checksum_status=checksum_status,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha=archive_sha, archive_bytes=archive_bytes,
                extracted_sha=extraction.sha256)

        if scan.data_rows == 0:
            return self._finish(
                target, STATUS_VALIDATION_FAILED, "the extracted CSV has no data rows",
                timestamp, checksum_status=checksum_status,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha=archive_sha, archive_bytes=archive_bytes,
                extracted_sha=extraction.sha256)

        records = normalize_rows(scan.rows, target, target.csv_filename)
        warnings = []
        in_month = []
        outside = 0
        for record in records:
            if target.month_start_utc <= record.timestamp_utc < target.month_end_utc:
                in_month.append(record)
            else:
                outside += 1
        if outside:
            warnings.append(
                f"{outside} row(s) fell outside {target.month_key} and were refused, not relabelled")

        policy = ValidationPolicy(as_of_utc=self._now().astimezone(timezone.utc))
        outcome = validate_dataset(in_month, policy)

        if not outcome.valid:
            return self._finish(
                target, STATUS_VALIDATION_FAILED,
                "no candle survived validation",
                timestamp, checksum_status=checksum_status,
                checksum_value=published_digest, checksum_filename=checksum_filename,
                archive_sha=archive_sha, archive_bytes=archive_bytes,
                extracted_sha=extraction.sha256,
                invalid_rows=scan.rejected_count + outside + outcome.rejected_rows,
                validation_codes=outcome.codes)

        gap_report = detect_gaps(outcome.valid, calendar=CRYPTO_CALENDAR, timeframe_minutes=1)
        normalized_path = self.normalized_path(target)
        normalized_sha = write_canonical_csv(outcome.valid, normalized_path)

        observed = len(outcome.valid)
        missing = max(0, target.expected_minutes - observed)
        if scan.rejected_count:
            warnings.append(
                f"{scan.rejected_count} malformed source row(s) were refused at the reader")
        if scan.header_present:
            warnings.append("the archive carried an unexpected header row; it was skipped by position")

        return self._finish(
            target, verification_status, "", timestamp,
            checksum_status=checksum_status,
            checksum_value=published_digest, checksum_filename=checksum_filename,
            archive_sha=archive_sha, archive_bytes=archive_bytes,
            extracted_sha=extraction.sha256,
            normalized_sha=normalized_sha, normalized_filename=target.csv_filename,
            records=outcome.valid, record_count=observed,
            expected_minutes=target.expected_minutes, observed_minutes=observed,
            missing=missing,
            unexplained=gap_report.unexplained_missing_minutes,
            unverified_closures=gap_report.unverified_closure_minutes,
            duplicate_rows=outcome.duplicate_rows,
            conflicting_rows=outcome.conflicting_duplicate_rows,
            invalid_rows=scan.rejected_count + outside + outcome.rejected_rows,
            max_gap=gap_report.max_gap_minutes, gap_count=gap_report.missing_intervals,
            validation_codes=outcome.codes, warnings=tuple(warnings),
            detail_extra=checksum_detail)

    # -------------------------------------------------------------- verify
    def verify_existing(self, target):
        """Re-verify an acquired month from the bytes on disk; no network at all."""
        timestamp = self._now().astimezone(timezone.utc)
        existing = manifest_module.read_json(self.manifest_path(target))
        if not existing:
            return AcquisitionOutcome(
                target=target, status=STATUS_VALIDATION_FAILED,
                detail="no manifest exists for this month; nothing to verify")
        problems = []
        for key, path in (
            ("archive_sha256", self.archive_path(target)),
            ("extracted_csv_sha256", self.csv_path(target)),
            ("normalized_sha256", self.normalized_path(target)),
        ):
            recorded = existing.get(key) or ""
            if not recorded:
                problems.append(f"{key} is not recorded")
                continue
            if not Path(path).is_file():
                problems.append(f"{path} is missing")
                continue
            observed = sha256_file(path)
            if observed != recorded:
                problems.append(f"{key} mismatch: recorded {recorded}, observed {observed}")
        status = existing.get("acquisition_status", "")
        if status not in (STATUS_VERIFIED, STATUS_ALREADY_VERIFIED):
            problems.append(f"recorded acquisition status is {status or 'absent'}")
        if problems:
            return AcquisitionOutcome(
                target=target, status=STATUS_VALIDATION_FAILED,
                detail="; ".join(problems),
                archive_path=str(self.archive_path(target)),
                csv_path=str(self.csv_path(target)),
                normalized_path=str(self.normalized_path(target)),
                manifest_path=str(self.manifest_path(target)))
        return AcquisitionOutcome(
            target=target, status=STATUS_ALREADY_VERIFIED,
            detail="archive, extracted CSV and normalized CSV all match the manifest",
            archive_path=str(self.archive_path(target)),
            csv_path=str(self.csv_path(target)),
            normalized_path=str(self.normalized_path(target)),
            manifest_path=str(self.manifest_path(target)),
            quality_path=str(self.quality_path(target)))

    # -------------------------------------------------------------- writing
    def _finish(
        self,
        target,
        status,
        detail,
        timestamp,
        *,
        checksum_status=STATUS_UNAVAILABLE,
        checksum_value="",
        checksum_filename="",
        archive_sha="",
        archive_bytes=0,
        extracted_sha="",
        normalized_sha="",
        normalized_filename="",
        records=(),
        record_count=0,
        expected_minutes=None,
        observed_minutes=0,
        missing=0,
        unexplained=0,
        unverified_closures=0,
        duplicate_rows=0,
        conflicting_rows=0,
        invalid_rows=0,
        max_gap=0,
        gap_count=0,
        validation_codes=(),
        warnings=(),
        detail_extra="",
    ):
        expected = target.expected_minutes if expected_minutes is None else expected_minutes
        if detail_extra and detail:
            detail = f"{detail} ({detail_extra})"
        elif detail_extra:
            detail = detail_extra
        manifest = AcquisitionManifest(
            provider="binance",
            market_type="SPOT",
            symbol=target.symbol,
            base_asset=target.base_asset,
            quote_asset=target.quote_asset,
            timeframe="M1",
            year=target.year,
            month=target.month,
            source_url=target.url,
            checksum_url=target.checksum_url,
            download_timestamp_utc=timestamp,
            archive_filename=target.archive_filename,
            archive_bytes=archive_bytes,
            archive_sha256=archive_sha,
            official_checksum_filename=checksum_filename or target.checksum_filename,
            official_checksum_value=checksum_value,
            official_checksum_status=checksum_status,
            extracted_filename=target.csv_filename,
            extracted_csv_sha256=extracted_sha,
            normalized_filename=normalized_filename or target.csv_filename,
            normalized_sha256=normalized_sha,
            provider_schema_version=manifest_module.PROVIDER_SCHEMA_VERSION,
            normalizer_version=manifest_module.NORMALIZER_VERSION,
            validation_version=manifest_module.VALIDATION_VERSION,
            record_count=record_count,
            first_timestamp_utc=records[0].timestamp_utc if records else None,
            last_timestamp_utc=records[-1].timestamp_utc if records else None,
            expected_minutes=expected,
            observed_minutes=observed_minutes,
            missing_minute_count=missing,
            unexplained_missing_minutes=unexplained,
            unverified_closure_minutes=unverified_closures,
            duplicate_count=duplicate_rows,
            conflicting_timestamp_count=conflicting_rows,
            invalid_row_count=invalid_rows,
            max_gap_minutes=max_gap,
            gap_count=gap_count,
            completeness_percentage=completeness_percentage(observed_minutes, expected),
            acquisition_status=status,
            detail=detail,
            validation_codes=tuple(validation_codes),
            warnings=tuple(warnings),
        )
        manifest_path = manifest_module.write_json(manifest.to_dict(), self.manifest_path(target))
        quality_path = manifest_module.write_json(
            manifest_module.quality_document(manifest), self.quality_path(target))
        return AcquisitionOutcome(
            target=target,
            status=status,
            detail=detail,
            manifest=manifest,
            archive_path=str(self.archive_path(target)) if Path(self.archive_path(target)).exists() else "",
            csv_path=str(self.csv_path(target)) if Path(self.csv_path(target)).exists() else "",
            normalized_path=(
                str(self.normalized_path(target)) if Path(self.normalized_path(target)).exists() else ""),
            manifest_path=str(manifest_path),
            quality_path=str(quality_path),
        )

    # ------------------------------------------------------------------ run
    def run(self, targets, verify_only=False, progress=None):
        """Acquire every target in order and return the outcomes."""
        outcomes = []
        for target in targets:
            outcome = self.acquire(target, verify_only=verify_only)
            outcomes.append(outcome)
            if progress is not None:
                progress(outcome)
        return tuple(outcomes)


def coverage_for(outcomes, symbol, interval, start_month, end_month, run_timestamp_utc):
    """Build a coverage report from the manifests of a completed run."""
    manifests = [outcome.manifest for outcome in outcomes if outcome.manifest is not None]
    return manifest_module.coverage_document(
        manifests, symbol, interval, start_month, end_month, run_timestamp_utc)


def dataset_status_for(manifest):
    """Map a month's quality onto the core dataset status vocabulary."""
    if manifest.acquisition_status not in (STATUS_VERIFIED, STATUS_ALREADY_VERIFIED):
        return DatasetStatus.REJECTED
    if manifest.invalid_row_count or manifest.missing_minute_count:
        return DatasetStatus.PARTIAL
    return DatasetStatus.VALIDATED
