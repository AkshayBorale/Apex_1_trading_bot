# Checksum verification and integrity

## 1. Two independent digests

| Layer | What is hashed | Where it is recorded |
|---|---|---|
| Provider checksum | the ZIP bytes, published by Binance at `<archive-url>.CHECKSUM` | `official_checksum_value`, `official_checksum_status` |
| Local SHA-256 | the same ZIP bytes, computed here | `archive_sha256` |
| Extracted CSV | the single CSV inside the ZIP | `extracted_csv_sha256` |
| Normalized CSV | the canonical output | `normalized_sha256` (manifest and quality report) |

The CHECKSUM document is a single line of `"<64 hex chars>  <filename>"`; the parser accepts
either the two-space or single-space separator and rejects anything that is not exactly one
64-hex digest, so a truncated HTML error page can never be mistaken for a checksum.

## 2. Status semantics

| `official_checksum_status` | Meaning |
|---|---|
| `VERIFIED` | the published digest was fetched and equals the local SHA-256 |
| `MISMATCH` | the published digest was fetched and differs — the archive is not used |
| `UNAVAILABLE` | the CHECKSUM document could not be fetched or parsed |

Only `VERIFIED` can produce `acquisition_status` `VERIFIED` or `ALREADY_VERIFIED`. A month
whose checksum was unavailable is reported as `DOWNLOADED`: the bytes are retained, but nothing
claims they were authenticated. The manifest constructor enforces this, so the invariant holds
even if a caller passes inconsistent arguments.

## 3. No-clobber publication

1. The archive is written to a **unique** temporary file (UUID-based name, never a fixed
   `.part`) in the destination directory, so two concurrent runs cannot corrupt each other.
2. After the download completes and the length/checksum checks pass, the temporary file is
   published with an atomic `os.link` (falling back to an exclusive-create copy where hard
   links are unsupported).
3. If the destination already exists, publication fails with `publication_conflict` /
   `already_exists` and the existing file is **kept byte-for-byte**. The partial download is
   removed.
4. The extracted raw CSV is written the same way, so an existing CSV is never overwritten.

Consequence: a repeated acquisition of the same month can never rewrite accepted raw data. If
Binance re-publishes a month with different bytes, the run surfaces a checksum mismatch against
the retained archive instead of silently replacing it; resolving that requires a deliberate
operator decision, not an automatic overwrite.

## 4. Independent verification

```bash
python3 tools/verify_binance_acquisition.py            # all symbols
python3 tools/verify_binance_acquisition.py --symbol ETHUSDT
```

The verifier imports nothing from `app`. For every manifest it:

* recomputes the archive SHA-256 and byte size;
* reads the ZIP and runs `testzip()` (CRC of every member);
* requires the archive to contain exactly the manifest's CSV filename;
* recomputes the extracted CSV digest and line count;
* converts the first and last open times independently (13-digit ms / 16-digit µs) and compares
  them with the manifest boundaries;
* recomputes the normalized CSV digest, checks the header and counts data rows;
* cross-checks the quality report's observed intervals and checksum status;
* fails if a manifest claims `VERIFIED` without a matched provider checksum.

Exit `0` means every artifact on disk reproduces its manifest. Exit `1` prints each discrepancy.

## 5. What verification does not prove

A matching digest proves the bytes are the bytes that were recorded, and — when the provider
checksum matched — that Binance published those bytes. It does **not** prove the exchange's own
aggregation is complete or correct, and it does not authorise trading use.
