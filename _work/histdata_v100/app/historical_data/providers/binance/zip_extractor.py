"""Safe extraction of the single CSV inside a Binance monthly kline archive.

Every entry is checked before a byte is written:

* the name must be a plain relative filename: no absolute path, no ``..``, no
  drive letter, no backslash, no directory component;
* the extension must be ``.csv``;
* the entry count, the uncompressed size and the compression ratio are capped,
  so a malicious or corrupt archive cannot fill the disk;
* the CRCs recorded in the ZIP central directory are verified against the bytes
  actually written.

Only the expected CSV is extracted.  Anything else in the archive is reported
as an unexpected member and left unextracted.  An existing raw CSV is never
overwritten: the extractor publishes with a no-clobber link and reports the
collision.
"""
import os
import uuid
import zlib
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile, is_zipfile

from ...checksums import sha256_file
from .exceptions import ExtractionError, UnsafeArchiveError

MAX_ENTRIES = 8
MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200
CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True)
class ExtractionResult:
    """What was actually extracted, with the evidence needed to trust it."""

    csv_path: str
    entry_name: str
    uncompressed_bytes: int
    sha256: str
    crc_verified: bool
    members: tuple
    unexpected_members: tuple
    already_present: bool = False

    def to_dict(self):
        return {
            "extracted_filename": self.entry_name,
            "extracted_path": self.csv_path,
            "uncompressed_bytes": self.uncompressed_bytes,
            "csv_sha256": self.sha256,
            "crc_verified": self.crc_verified,
            "archive_members": list(self.members),
            "unexpected_members": list(self.unexpected_members),
            "already_present": self.already_present,
        }


def _safe_member_name(name):
    """Return the member name if it is a plain CSV filename, else raise."""
    if not name or name != name.strip():
        raise UnsafeArchiveError(f"archive entry has a blank or padded name: {name!r}")
    if "\\" in name:
        raise UnsafeArchiveError(f"archive entry contains a backslash: {name!r}")
    if name.startswith("/") or name.startswith("\\"):
        raise UnsafeArchiveError(f"archive entry uses an absolute path: {name!r}")
    if len(name) > 1 and name[1] == ":":
        raise UnsafeArchiveError(f"archive entry uses a drive letter: {name!r}")
    parts = name.split("/")
    if len(parts) != 1:
        raise UnsafeArchiveError(f"archive entry contains a directory component: {name!r}")
    if parts[0] in (".", ".."):
        raise UnsafeArchiveError(f"archive entry escapes the extraction directory: {name!r}")
    if not name.lower().endswith(".csv"):
        raise UnsafeArchiveError(f"archive entry is not a CSV file: {name!r}")
    return name


def extract_single_csv(
    archive_path,
    destination_directory,
    expected_filename,
    max_entries=MAX_ENTRIES,
    max_uncompressed_bytes=MAX_UNCOMPRESSED_BYTES,
    max_compression_ratio=MAX_COMPRESSION_RATIO,
):
    """Extract ``expected_filename`` from ``archive_path`` into the destination.

    Raises :class:`UnsafeArchiveError` for a hostile archive,
    :class:`ExtractionError` for a corrupt one, and returns the evidence on
    success.  The archive itself is only ever read.
    """
    archive = Path(archive_path)
    destination_directory = Path(destination_directory)
    if not archive.is_file():
        raise ExtractionError(f"archive does not exist: {archive}")
    if not is_zipfile(archive):
        raise ExtractionError(f"not a valid ZIP archive: {archive}")
    _safe_member_name(expected_filename)

    try:
        with ZipFile(archive) as handle:
            members = handle.infolist()
            names = tuple(member.filename for member in members)
            if len(members) > max_entries:
                raise UnsafeArchiveError(
                    f"archive holds {len(members)} entries, over the {max_entries} limit")
            # Every name is validated before anything is opened: a hostile entry
            # anywhere in the archive rejects the whole archive.
            for name in names:
                _safe_member_name(name)
            if expected_filename not in names:
                raise ExtractionError(
                    f"archive does not contain {expected_filename!r}; it holds {names}")
            # An unexpected but safe CSV is reported, never extracted.
            unexpected = tuple(name for name in names if name != expected_filename)

            member = handle.getinfo(expected_filename)
            if member.file_size > max_uncompressed_bytes:
                raise UnsafeArchiveError(
                    f"{expected_filename} declares {member.file_size} uncompressed bytes, "
                    f"over the {max_uncompressed_bytes} limit")
            if member.file_size and member.compress_size:
                ratio = member.file_size / member.compress_size
                if ratio > max_compression_ratio:
                    raise UnsafeArchiveError(
                        f"{expected_filename} has a compression ratio of {ratio:.0f}:1, "
                        f"over the {max_compression_ratio}:1 limit")
            if member.file_size == 0:
                raise ExtractionError(f"{expected_filename} is empty in the archive")

            destination_directory.mkdir(parents=True, exist_ok=True)
            target = destination_directory / expected_filename
            temporary = _unique_temporary(target)
            try:
                written, crc = _write_member(handle, member, temporary, max_uncompressed_bytes)
                if crc != member.CRC:
                    raise ExtractionError(
                        f"CRC mismatch for {expected_filename}: archive declares "
                        f"{member.CRC:08x}, extracted bytes hash to {crc:08x}")
                digest = sha256_file(temporary)
                if target.exists():
                    existing = sha256_file(target)
                    if existing != digest:
                        raise ExtractionError(
                            f"refusing to overwrite an existing raw CSV with different "
                            f"content: {target}")
                    os.unlink(temporary)
                    return ExtractionResult(
                        csv_path=str(target), entry_name=expected_filename,
                        uncompressed_bytes=written, sha256=existing, crc_verified=True,
                        members=names, unexpected_members=unexpected, already_present=True)
                _publish_no_clobber(temporary, target)
                return ExtractionResult(
                    csv_path=str(target), entry_name=expected_filename,
                    uncompressed_bytes=written, sha256=digest, crc_verified=True,
                    members=names, unexpected_members=unexpected)
            finally:
                _discard(temporary)
    except BadZipFile as error:
        raise ExtractionError(f"corrupt ZIP archive {archive}: {error}") from None


def _write_member(handle, member, temporary, max_uncompressed_bytes):
    crc = 0
    written = 0
    with handle.open(member) as source, open(temporary, "wb") as sink:
        while True:
            chunk = source.read(CHUNK_BYTES)
            if not chunk:
                break
            written += len(chunk)
            if written > max_uncompressed_bytes:
                raise UnsafeArchiveError(
                    f"{member.filename} exceeds the {max_uncompressed_bytes} byte limit")
            crc = zlib.crc32(chunk, crc)
            sink.write(chunk)
    return written, crc & 0xFFFFFFFF


def _unique_temporary(target):
    for _ in range(16):
        candidate = target.parent / f".{target.name}.{uuid.uuid4().hex}.partial"
        if not candidate.exists():
            return candidate
    raise ExtractionError("could not allocate a unique temporary filename")


def _publish_no_clobber(temporary, target):
    try:
        os.link(temporary, target)
    except FileExistsError:
        raise ExtractionError(f"refusing to overwrite an existing raw CSV: {target}") from None


def _discard(path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass
