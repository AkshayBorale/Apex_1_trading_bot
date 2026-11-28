"""HTTP transport for historical-data downloads.

This is the only place in the pipeline that opens a socket.  It lives in
``tools/`` because ``app/`` is statically audited as offline: importing this
module from application code would break that guarantee.

The transport deliberately does the minimum:

* it downloads to a *unique* temporary file in the destination directory and
  publishes it with a no-clobber link, so a failed, interrupted or concurrent
  download can never overwrite an existing raw archive;
* it refuses anything but HTTPS on an allowlisted host, and it re-checks the
  final URL after redirects so a redirect cannot move the download to an
  unapproved host;
* it records the observed SHA-256 and byte count, and compares them against a
  provider-published digest when one is supplied;
* it classifies HTTP failures: a 404 is "the archive does not exist" and is not
  retried, throttling and server errors are retried with bounded backoff, and
  other client errors fail immediately;
* it never edits, trims or re-encodes the raw bytes.  A provider archive is
  evidence, not a work product.

TLS verification is never disabled and no cookie jar or account credential is
ever attached: public archives need neither.

Usage::

    python3 tools/historical_data_download.py --url URL --destination PATH \
        [--expected-sha256 HEX] [--attempts 3] [--max-bytes N]

Exit codes: 0 success or already present, 2 checksum mismatch, 3 transport
failure, 4 archive not available, 5 refused (policy or size).
"""
import argparse
import errno
import hashlib
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

USER_AGENT = "APEX-1M-historical-data/1.1 (+offline pipeline; contact: local)"
CHUNK_BYTES = 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_MAX_BYTES = 512 * 1024 * 1024
DEFAULT_ATTEMPTS = 3
MAX_BACKOFF_SECONDS = 30.0
MAX_RETRY_AFTER_SECONDS = 60.0

#: Public archive hosts this pipeline is allowed to talk to.
ALLOWED_HOSTS = frozenset({"data.binance.vision"})

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
UNAVAILABLE_STATUS = frozenset({404, 410})


class DownloadPolicyError(RuntimeError):
    """The request itself is not permitted (scheme, host, or size policy)."""


class _TooLarge(Exception):
    """The response exceeded the configured byte ceiling."""


def _sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_expected(expected_sha256):
    if not expected_sha256:
        return ""
    wanted = expected_sha256.strip().lower()
    if wanted.startswith("sha256:"):
        wanted = wanted[len("sha256:"):]
    return wanted


def _validate_url(url, allowed_hosts):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https":
        raise DownloadPolicyError(f"only https downloads are permitted, got {parsed.scheme!r}")
    if not parsed.hostname:
        raise DownloadPolicyError("url has no hostname")
    host = parsed.hostname.lower()
    if host not in allowed_hosts:
        raise DownloadPolicyError(f"host {host!r} is not an approved archive host")
    return host


def _unique_temporary(target):
    """A collision-safe temporary path in the destination directory.

    The name is unique per call, so two pipelines downloading the same archive
    concurrently never share a temporary file.
    """
    for _ in range(16):
        candidate = target.parent / f".{target.name}.{uuid.uuid4().hex}.partial"
        if not candidate.exists():
            return candidate
    raise DownloadPolicyError("could not allocate a unique temporary filename")


def _publish_no_clobber(temporary, target):
    """Move ``temporary`` to ``target`` without ever replacing an existing file.

    The link is atomic on the same filesystem; on filesystems that refuse hard
    links an exclusive-create copy is used instead, which still fails rather
    than overwriting.
    """
    try:
        os.link(temporary, target)
    except FileExistsError:
        raise
    except OSError as error:
        if error.errno not in (errno.EXDEV, errno.EPERM, errno.ENOTSUP, errno.EMLINK, errno.EACCES):
            raise
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            descriptor = os.open(target, flags, 0o644)
        except FileExistsError:
            raise
        with os.fdopen(descriptor, "wb") as destination, open(temporary, "rb") as source:
            while True:
                chunk = source.read(CHUNK_BYTES)
                if not chunk:
                    break
                destination.write(chunk)
    os.unlink(temporary)


def _discard(path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _retry_after_seconds(headers):
    if not headers:
        return None
    raw = headers.get("Retry-After")
    if not raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value < 0:
        return None
    return min(value, MAX_RETRY_AFTER_SECONDS)


def _result(status, url, target, **extra):
    payload = {
        "status": status,
        "url": url,
        "destination": str(target),
        "bytes_written": 0,
        "sha256": "",
        "expected_sha256": "",
        "attempts": 0,
        "http_status": None,
        "detail": "",
    }
    payload.update(extra)
    return payload


def download(
    url,
    destination,
    expected_sha256=None,
    attempts=DEFAULT_ATTEMPTS,
    timeout=DEFAULT_TIMEOUT_SECONDS,
    max_bytes=DEFAULT_MAX_BYTES,
    allowed_hosts=None,
    opener=None,
    sleep=time.sleep,
    backoff_base=1.0,
):
    """Download ``url`` to ``destination`` and return a result dictionary.

    ``destination`` is never overwritten.  When it already exists the call
    returns ``status="already_exists"`` with the digest of the existing bytes so
    the caller can decide whether it is the same verified archive.

    The temporary file is unique to this call and lives beside the destination,
    so publication is atomic and a concurrent writer cannot be clobbered.
    """
    allowed = ALLOWED_HOSTS if allowed_hosts is None else frozenset(
        host.lower() for host in allowed_hosts)
    target = Path(destination)
    expected = _normalize_expected(expected_sha256)
    try:
        _validate_url(url, allowed)
    except DownloadPolicyError as error:
        return _result("refused", url, target, expected_sha256=expected, detail=str(error))

    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists():
        if not target.is_file():
            return _result("failed", url, target, expected_sha256=expected,
                           detail="destination exists and is not a regular file")
        existing = _sha256_of(target)
        if expected and existing == expected:
            return _result("already_exists", url, target, sha256=existing,
                           expected_sha256=expected, bytes_written=target.stat().st_size,
                           detail="existing archive already matches the expected digest")
        return _result("already_exists", url, target, sha256=existing,
                       expected_sha256=expected, bytes_written=target.stat().st_size,
                       detail="existing archive retained; a differing archive is never overwritten")

    opener = opener or urllib.request.urlopen
    attempts = max(1, int(attempts))
    last_detail = ""
    last_status = None

    for attempt in range(1, attempts + 1):
        temporary = None
        try:
            temporary = _unique_temporary(target)
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            digest = hashlib.sha256()
            written = 0
            with opener(request, timeout=timeout) as response:
                effective_url = response.geturl() if hasattr(response, "geturl") else url
                final_host = urllib.parse.urlsplit(effective_url).hostname or ""
                if final_host.lower() not in allowed:
                    return _result("refused", url, target, expected_sha256=expected,
                                   attempts=attempt,
                                   detail=f"redirected to unapproved host {final_host!r}")
                status = getattr(response, "status", None) or 200
                last_status = status
                declared_length = None
                headers = getattr(response, "headers", None)
                if headers is not None:
                    raw_length = headers.get("Content-Length")
                    if raw_length:
                        try:
                            declared_length = int(raw_length)
                        except (TypeError, ValueError):
                            declared_length = None
                with open(temporary, "wb") as handle:
                    while True:
                        chunk = response.read(CHUNK_BYTES)
                        if not chunk:
                            break
                        written += len(chunk)
                        if max_bytes and written > max_bytes:
                            raise _TooLarge(
                                f"response exceeded the {max_bytes} byte limit")
                        handle.write(chunk)
                        digest.update(chunk)
            if declared_length is not None and written != declared_length:
                last_detail = (f"incomplete response: {written} bytes received of "
                               f"{declared_length} declared")
                _discard(temporary)
                temporary = None
                if attempt < attempts:
                    sleep(min(backoff_base * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS))
                continue
            if written == 0:
                last_detail = "empty response body"
                _discard(temporary)
                temporary = None
                continue
            observed = digest.hexdigest()
            if expected and observed != expected:
                _discard(temporary)
                temporary = None
                return _result("checksum_mismatch", url, target,
                               bytes_written=written, sha256=observed,
                               expected_sha256=expected, attempts=attempt,
                               http_status=status,
                               detail="downloaded bytes do not match the published digest")
            try:
                _publish_no_clobber(temporary, target)
            except FileExistsError:
                _discard(temporary)
                temporary = None
                return _result("publication_conflict", url, target,
                               bytes_written=written, sha256=observed,
                               expected_sha256=expected, attempts=attempt,
                               http_status=status,
                               detail="another process published this archive first; it was kept")
            temporary = None
            return _result("downloaded", url, target, bytes_written=written,
                           sha256=observed, expected_sha256=expected,
                           attempts=attempt, http_status=status, detail="")
        except urllib.error.HTTPError as error:
            last_status = error.code
            last_detail = f"HTTPError: {error.code} {error.reason}"
            if error.code in UNAVAILABLE_STATUS:
                if temporary is not None:
                    _discard(temporary)
                return _result("not_available", url, target, expected_sha256=expected,
                               attempts=attempt, http_status=error.code,
                               detail=f"HTTP {error.code}: archive is not published by the provider")
            if error.code not in RETRYABLE_STATUS:
                if temporary is not None:
                    _discard(temporary)
                return _result("failed", url, target, expected_sha256=expected,
                               attempts=attempt, http_status=error.code,
                               detail=last_detail)
            if attempt < attempts:
                wait = _retry_after_seconds(getattr(error, "headers", None))
                if wait is None:
                    wait = min(backoff_base * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS)
                sleep(wait)
        except _TooLarge as error:
            if temporary is not None:
                _discard(temporary)
            return _result("too_large", url, target, expected_sha256=expected,
                           attempts=attempt, http_status=last_status, detail=str(error))
        except DownloadPolicyError as error:
            if temporary is not None:
                _discard(temporary)
            return _result("refused", url, target, expected_sha256=expected,
                           attempts=attempt, detail=str(error))
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_detail = f"{type(error).__name__}: {error}"
            if temporary is not None:
                _discard(temporary)
            if attempt < attempts:
                sleep(min(backoff_base * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS))
        except Exception as error:  # transport stubs and unexpected socket errors
            last_detail = f"{type(error).__name__}: {error}"
            if temporary is not None:
                _discard(temporary)
            if attempt < attempts:
                sleep(min(backoff_base * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS))
        finally:
            if temporary is not None:
                _discard(temporary)

    return _result("failed", url, target, expected_sha256=expected,
                   attempts=attempts, http_status=last_status, detail=last_detail)


def fetch_text(url, max_bytes=64 * 1024, timeout=30, attempts=DEFAULT_ATTEMPTS,
               allowed_hosts=None, opener=None, sleep=time.sleep, backoff_base=1.0):
    """Fetch a small text document (a provider checksum file) safely.

    The same policy as :func:`download` applies: HTTPS only, allowlisted host,
    redirect host re-checked, bounded retries, bounded size.  Returns
    ``status`` in ``fetched``/``not_available``/``failed``/``refused``.
    """
    allowed = ALLOWED_HOSTS if allowed_hosts is None else frozenset(
        host.lower() for host in allowed_hosts)
    try:
        _validate_url(url, allowed)
    except DownloadPolicyError as error:
        return {"status": "refused", "url": url, "text": "", "http_status": None,
                "attempts": 0, "detail": str(error)}
    opener = opener or urllib.request.urlopen
    last_detail = ""
    last_status = None
    for attempt in range(1, max(1, int(attempts)) + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with opener(request, timeout=timeout) as response:
                effective_url = response.geturl() if hasattr(response, "geturl") else url
                final_host = urllib.parse.urlsplit(effective_url).hostname or ""
                if final_host.lower() not in allowed:
                    return {"status": "refused", "url": url, "text": "",
                            "http_status": getattr(response, "status", None),
                            "attempts": attempt,
                            "detail": f"redirected to unapproved host {final_host!r}"}
                last_status = getattr(response, "status", None) or 200
                payload = response.read(max_bytes + 1)
            if len(payload) > max_bytes:
                return {"status": "failed", "url": url, "text": "", "http_status": last_status,
                        "attempts": attempt,
                        "detail": f"document exceeded the {max_bytes} byte limit"}
            try:
                text = payload.decode("utf-8")
            except UnicodeDecodeError:
                return {"status": "failed", "url": url, "text": "", "http_status": last_status,
                        "attempts": attempt, "detail": "document is not valid UTF-8"}
            return {"status": "fetched", "url": url, "text": text,
                    "http_status": last_status, "attempts": attempt, "detail": ""}
        except urllib.error.HTTPError as error:
            last_status = error.code
            last_detail = f"HTTPError: {error.code} {error.reason}"
            if error.code in UNAVAILABLE_STATUS:
                return {"status": "not_available", "url": url, "text": "",
                        "http_status": error.code, "attempts": attempt,
                        "detail": f"HTTP {error.code}: document is not published"}
            if error.code not in RETRYABLE_STATUS:
                return {"status": "failed", "url": url, "text": "", "http_status": error.code,
                        "attempts": attempt, "detail": last_detail}
            if attempt < attempts:
                wait = _retry_after_seconds(getattr(error, "headers", None))
                if wait is None:
                    wait = min(backoff_base * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS)
                sleep(wait)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_detail = f"{type(error).__name__}: {error}"
            if attempt < attempts:
                sleep(min(backoff_base * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS))
    return {"status": "failed", "url": url, "text": "", "http_status": last_status,
            "attempts": max(1, int(attempts)), "detail": last_detail}


EXIT_CODES = {
    "downloaded": 0,
    "already_exists": 0,
    "checksum_mismatch": 2,
    "failed": 3,
    "not_available": 4,
    "refused": 5,
    "too_large": 5,
    "publication_conflict": 3,
}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Download a historical data archive without mutating or overwriting it.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--expected-sha256", default="")
    parser.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    arguments = parser.parse_args(argv)

    result = download(
        arguments.url,
        arguments.destination,
        expected_sha256=arguments.expected_sha256 or None,
        attempts=arguments.attempts,
        timeout=arguments.timeout,
        max_bytes=arguments.max_bytes,
    )
    for key in ("status", "url", "destination", "bytes_written", "sha256",
                "expected_sha256", "attempts", "http_status", "detail"):
        print(f"{key}: {result[key]}")
    return EXIT_CODES.get(result["status"], 3)


if __name__ == "__main__":
    sys.exit(main())
