"""SHA-256 verification and manifest emission.

The offline core never opens a socket.  This module only hashes bytes that are
already on disk, compares them against a provider-published digest, and writes
the provenance manifest beside the dataset.  Nothing here mutates a raw file.

Why this exists: a provider archive can be silently re-published, and a
truncated or corrupted download looks exactly like a valid one until it is
parsed.  Recording the digest at download time and re-checking it on every later
read is the only way to prove the analysis ran on the bytes the manifest claims.
"""
import hashlib
import json
from pathlib import Path

from .exceptions import ChecksumMismatch, ManifestError
from .models import DatasetManifest

CHUNK_BYTES = 1024 * 1024


def sha256_bytes(payload):
    """Return the lowercase hex SHA-256 of ``payload``."""
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise TypeError("sha256_bytes expects bytes")
    return hashlib.sha256(bytes(payload)).hexdigest()


def sha256_file(path):
    """Return the lowercase hex SHA-256 of a file, streamed in chunks."""
    digest = hashlib.sha256()
    seen = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(CHUNK_BYTES)
            if not chunk:
                break
            seen += len(chunk)
            digest.update(chunk)
    if seen == 0:
        raise ChecksumMismatch(f"refusing to digest an empty file: {path}")
    return digest.hexdigest()


def normalize_digest(value):
    """Validate and normalise a provider-supplied digest string."""
    if not isinstance(value, str):
        raise ChecksumMismatch("a checksum must be a string")
    candidate = value.strip().lower()
    if candidate.startswith("sha256:"):
        candidate = candidate[len("sha256:"):]
    if len(candidate) != 64 or any(character not in "0123456789abcdef" for character in candidate):
        raise ChecksumMismatch(f"not a 64-character hex SHA-256 digest: {value!r}")
    return candidate


def verify_sha256(path, expected, label="file"):
    """Verify ``path`` against ``expected`` and return the observed digest.

    The comparison is constant-time with respect to digest content, so a
    mismatch report cannot be used to probe how much of the digest is correct.
    """
    observed = sha256_file(path)
    wanted = normalize_digest(expected)
    if not _constant_time_equals(observed, wanted):
        raise ChecksumMismatch(
            f"{label} checksum mismatch for {path}: expected {wanted}, observed {observed}"
        )
    return observed


def _constant_time_equals(left, right):
    if len(left) != len(right):
        return False
    difference = 0
    for a, b in zip(left.encode("ascii"), right.encode("ascii")):
        difference |= a ^ b
    return difference == 0


def verify_manifest_file(manifest, base_directory):
    """Re-verify a manifest's raw and normalized digests against files on disk.

    Raises :class:`ChecksumMismatch` on the first file that does not match and
    :class:`ManifestError` when the manifest names no files.
    """
    if not isinstance(manifest, DatasetManifest):
        raise ManifestError("verify_manifest_file expects a DatasetManifest")
    base = Path(base_directory)
    checked = []
    for attribute, filename in (
        ("raw_sha256", manifest.raw_filename),
        ("normalized_sha256", manifest.normalized_filename),
    ):
        target = base / filename
        if not target.is_file():
            raise ManifestError(f"manifest references a missing file: {filename}")
        verify_sha256(target, getattr(manifest, attribute), label=attribute)
        checked.append(filename)
    return tuple(checked)


def manifest_path(directory, dataset_id):
    """Return the conventional manifest path for a dataset directory."""
    return Path(directory) / f"{dataset_id}.manifest.json"


def write_manifest(manifest, directory):
    """Write ``manifest`` as canonical JSON and return its path.

    The JSON is written with sorted keys and no trailing whitespace so the
    manifest's own bytes are reproducible.  The file is written atomically: a
    partially written manifest would be worse than no manifest.
    """
    if not isinstance(manifest, DatasetManifest):
        raise ManifestError("write_manifest expects a DatasetManifest")
    target = manifest_path(directory, manifest.dataset_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(manifest.to_dict(), indent=2, sort_keys=True, ensure_ascii=False)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(payload + "\n", encoding="utf-8")
    temporary.replace(target)
    return target


def read_manifest(path):
    """Read a manifest JSON file and return the raw dictionary.

    The dictionary is returned as-is so callers can inspect unknown fields
    rather than silently discarding them.  Schema construction is the caller's
    explicit decision, not an implicit side effect of reading.
    """
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ManifestError(f"manifest is not a JSON object: {path}")
    return document


def manifest_sha256(path):
    """Return the digest of the manifest file itself, for chaining provenance."""
    return sha256_file(path)
