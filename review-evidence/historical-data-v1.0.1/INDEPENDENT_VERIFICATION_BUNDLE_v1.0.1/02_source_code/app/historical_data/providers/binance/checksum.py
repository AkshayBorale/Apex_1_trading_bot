"""Provider checksum documents and digest verification.

Binance publishes one ``<archive>.zip.CHECKSUM`` file beside each monthly
archive.  The document is ``sha256sum`` compatible::

    <64 hex digits>  <archive filename>

Older files sometimes carry a ``*`` binary marker before the filename, so both
forms are accepted.  A missing document is reported as ``UNAVAILABLE`` and a
mismatch as ``MISMATCH``: neither is ever reported as a successful verification.
"""
import hashlib
from dataclasses import dataclass
from pathlib import Path

from ...checksums import normalize_digest, sha256_file
from .exceptions import ChecksumDocumentError

STATUS_VERIFIED = "VERIFIED"
STATUS_MISMATCH = "MISMATCH"
STATUS_UNAVAILABLE = "UNAVAILABLE"
STATUS_UNPARSABLE = "UNPARSABLE"

CHECKSUM_STATUSES = (STATUS_VERIFIED, STATUS_MISMATCH, STATUS_UNAVAILABLE, STATUS_UNPARSABLE)


@dataclass(frozen=True)
class ChecksumVerdict:
    """The outcome of comparing a local digest with the provider's document."""

    status: str
    expected: str = ""
    observed: str = ""
    detail: str = ""

    def __post_init__(self):
        if self.status not in CHECKSUM_STATUSES:
            raise ChecksumDocumentError(f"unknown checksum status: {self.status!r}")

    @property
    def verified(self):
        return self.status == STATUS_VERIFIED

    def to_dict(self):
        return {
            "status": self.status,
            "expected_sha256": self.expected,
            "observed_sha256": self.observed,
            "detail": self.detail,
        }


def parse_checksum_document(text):
    """Parse a ``sha256sum`` document into ``{filename: digest}``.

    Blank lines are ignored.  Any non-blank line that does not carry a digest
    and a filename makes the document unparsable: a partially understood
    checksum file must not be used to claim verification.
    """
    if text is None:
        raise ChecksumDocumentError("checksum document is missing")
    entries = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 2:
            raise ChecksumDocumentError(
                f"checksum line {number} is not '<digest>  <filename>': {raw!r}")
        digest, filename = parts[0], parts[1].lstrip("*")
        try:
            normalized = normalize_digest(digest)
        except Exception:
            raise ChecksumDocumentError(
                f"checksum line {number} does not carry a SHA-256 digest: {digest!r}") from None
        if not filename:
            raise ChecksumDocumentError(f"checksum line {number} names no file")
        if filename in entries and entries[filename] != normalized:
            raise ChecksumDocumentError(
                f"checksum document gives two different digests for {filename!r}")
        entries[filename] = normalized
    if not entries:
        raise ChecksumDocumentError("checksum document contains no entries")
    return entries


def digest_for(text, filename):
    """Return the published digest for ``filename``, or raise when absent."""
    entries = parse_checksum_document(text)
    if filename not in entries:
        raise ChecksumDocumentError(
            f"checksum document does not cover {filename!r} "
            f"(covers {', '.join(sorted(entries))})")
    return entries[filename]


def verify_file(path, expected_digest, filename=""):
    """Compare a local file's digest with a published digest."""
    target = Path(path)
    if not target.is_file():
        raise ChecksumDocumentError(f"cannot verify a missing file: {target}")
    try:
        wanted = normalize_digest(expected_digest)
    except Exception as error:
        return ChecksumVerdict(STATUS_UNPARSABLE, detail=str(error))
    observed = sha256_file(target)
    if observed == wanted:
        return ChecksumVerdict(STATUS_VERIFIED, expected=wanted, observed=observed,
                               detail=f"published digest matched {filename or target.name}")
    return ChecksumVerdict(STATUS_MISMATCH, expected=wanted, observed=observed,
                           detail=f"published digest did not match {filename or target.name}")


def verify_with_document(path, document_text, filename):
    """Verify ``path`` against the provider document for ``filename``.

    A document that cannot be parsed or does not name the file yields
    ``UNPARSABLE`` rather than an exception, because the acquisition must be able
    to record "checksum unavailable" honestly.
    """
    try:
        expected = digest_for(document_text, filename)
    except ChecksumDocumentError as error:
        return ChecksumVerdict(STATUS_UNPARSABLE, detail=str(error))
    return verify_file(path, expected, filename=filename)


def sha256_of(path):
    """Digest a file, for callers that only need the observed value."""
    return sha256_file(path)


def sha256_hex(payload):
    return hashlib.sha256(payload).hexdigest()
