"""Host clock authority backed by authenticated Chrony/NTS status.

The adapter queries only the local Chrony command interface. chronyd, not this
process, performs NTS network synchronization. If health cannot be established,
sampling fails closed. The public validation and recovery APIs obtain time only
from this process-installed authority; no caller-supplied clock is accepted.
"""
from __future__ import annotations

import hashlib
import math
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone


class ClockFault(RuntimeError):
    """Trusted host time could not be established safely."""


@dataclass(frozen=True)
class ClockSample:
    wall_utc: datetime
    monotonic_ns: int
    source_id: str
    uncertainty_ms: float
    sample_id: str
    synchronized: bool = True


def _fields(output: str) -> dict[str, str]:
    result = {}
    for line in output.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        if key:
            result[key] = value.strip()
    return result


def _number(value: str, field: str) -> float:
    match = re.match(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)", value or "")
    if match is None:
        raise ClockFault("CHRONY_INVALID_" + field.upper().replace(" ", "_"))
    number = float(match.group(1))
    if number != number or number in (float("inf"), float("-inf")):
        raise ClockFault("CHRONY_NONFINITE_" + field.upper().replace(" ", "_"))
    return number


def _duration_seconds(value: str) -> float:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([mhdy]?)", value.strip())
    if match is None:
        raise ClockFault("CHRONY_INVALID_SOURCE_AGE")
    amount = float(match.group(1))
    unit = match.group(2)
    scale = {"": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0, "y": 31536000.0}[unit]
    seconds = amount * scale
    if not math.isfinite(seconds):
        raise ClockFault("CHRONY_INVALID_SOURCE_AGE")
    return seconds


def _selected_source(sources_output: str, approved_sources: frozenset[str], max_age: float) -> tuple[str, float]:
    selected = []
    for line in sources_output.splitlines():
        parts = line.split()
        if not parts or parts[0] != "^*":
            continue
        # A selected row that cannot be parsed is not equivalent to no row:
        # accepting another row must not hide malformed selected-source data.
        if len(parts) < 6:
            raise ClockFault("CHRONY_INVALID_SELECTED_SOURCE")
        source = parts[1]
        try:
            reach = int(parts[4], 8)
            age = _duration_seconds(parts[5])
        except (ValueError, IndexError):
            raise ClockFault("CHRONY_INVALID_SELECTED_SOURCE")
        if source not in approved_sources:
            raise ClockFault("CHRONY_SOURCE_NOT_APPROVED")
        if reach <= 0 or age > max_age:
            raise ClockFault("CHRONY_SOURCE_STALE_OR_UNREACHABLE")
        selected.append((source, age))
    if len(selected) != 1:
        raise ClockFault("CHRONY_SELECTED_SOURCE_AMBIGUOUS")
    return selected[0]


def _require_nts(authdata_output: str, selected_source: str) -> None:
    # Require exactly one authdata row with the exact ten-field Chrony
    # contract for the selected source. Duplicate, truncated, or extended
    # rows are ambiguous/unsupported and must fail closed.
    matching = [
        line.split() for line in authdata_output.splitlines()
        if line.split() and line.split()[0] == selected_source
    ]
    if len(matching) != 1 or len(matching[0]) != 10:
        raise ClockFault("CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED")
    parts = matching[0]
    try:
        key_id, algorithm, key_length = int(parts[2]), int(parts[3]), int(parts[4])
        last_key_age = _duration_seconds(parts[5])
        attempts, naks, cookies, cookie_length = map(int, parts[6:10])
    except (ValueError, OverflowError, ClockFault):
        raise ClockFault("CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED")

    # Chrony documents NTS AEAD identifiers 15 (AES-SIV-CMAC-256) and
    # 30 (AES-128-GCM-SIV), with corresponding 256-bit and 128-bit keys.
    # KeyID starts at zero after the first successful NTS-KE exchange.
    # Atmp > 1 indicates a problem; Cook < 8 indicates a cookie problem.
    expected_key_lengths = {15: 256, 30: 128}
    if (parts[1] != "NTS" or key_id < 0
            or algorithm not in expected_key_lengths
            or key_length != expected_key_lengths[algorithm]
            or not math.isfinite(last_key_age) or last_key_age < 0
            or not 0 <= attempts <= 1 or naks != 0
            or cookies < 8 or cookie_length <= 0):
        raise ClockFault("CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED")


class ChronyNTSClock:
    """Fail-closed NTS-backed host clock sampler for Ubuntu/Linux deployments.

    The local Chrony daemon must allow read-only monitoring commands from
    127.0.0.1 and expose authdata via its opencommands directive. The trusted
    host bootstrap must provide the exact approved NTS source hostnames from
    deployment configuration. This module invokes a fixed chronyc executable
    against loopback only; it does not open a Python socket or contact a broker.
    """

    def __init__(
        self,
        *,
        approved_sources,
        max_stratum=4,
        max_system_offset_ms=500.0,
        max_root_dispersion_ms=250.0,
        max_uncertainty_ms=750.0,
        max_source_age_seconds=120.0,
        max_clock_step_ms=500.0,
        max_probe_seconds=3.0,
    ):
        if isinstance(approved_sources, (str, bytes)):
            raise ValueError("explicit approved NTS source allowlist required")
        sources = frozenset(approved_sources)
        if not sources or any(type(x) is not str or not x or x.strip() != x for x in sources):
            raise ValueError("explicit approved NTS source allowlist required")
        if type(max_stratum) is not int or max_stratum < 1:
            raise ValueError("max_stratum must be a positive integer")
        for name, value in (
            ("max_system_offset_ms", max_system_offset_ms),
            ("max_root_dispersion_ms", max_root_dispersion_ms),
            ("max_uncertainty_ms", max_uncertainty_ms),
            ("max_source_age_seconds", max_source_age_seconds),
            ("max_clock_step_ms", max_clock_step_ms),
            ("max_probe_seconds", max_probe_seconds),
        ):
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(name + " must be positive")
        self.approved_sources = sources
        self.max_stratum = max_stratum
        self.max_system_offset_ms = float(max_system_offset_ms)
        self.max_root_dispersion_ms = float(max_root_dispersion_ms)
        self.max_uncertainty_ms = float(max_uncertainty_ms)
        self.max_source_age_seconds = float(max_source_age_seconds)
        self.max_clock_step_ms = float(max_clock_step_ms)
        self.max_probe_seconds = float(max_probe_seconds)
        self._last_sample: ClockSample | None = None
        self._fault_latched = False
        self._lock = threading.Lock()

    def _command(self, name: str) -> str:
        try:
            result = subprocess.run(
                ["/usr/bin/chronyc", "-h", "127.0.0.1", "-N", name],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=1.0,
                check=False,
                env={"LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ClockFault("CHRONY_COMMAND_UNAVAILABLE_" + name.upper()) from exc
        if result.returncode != 0 or not isinstance(result.stdout, str):
            raise ClockFault("CHRONY_COMMAND_FAILED_" + name.upper())
        return result.stdout

    def _read_healthy_sample(self) -> ClockSample:
        probe_start = time.monotonic_ns()
        probe_wall_start_ns = time.time_ns()
        if (type(probe_start) is not int or probe_start < 0
                or type(probe_wall_start_ns) is not int or probe_wall_start_ns <= 0):
            raise ClockFault("CLOCK_START_SAMPLE_INVALID")
        tracking = _fields(self._command("tracking"))
        sources_output = self._command("sources")
        authdata_output = self._command("authdata")
        wall_ns = time.time_ns()
        mono_ns = time.monotonic_ns()
        if type(wall_ns) is not int or wall_ns <= 0 or type(mono_ns) is not int or mono_ns < probe_start:
            raise ClockFault("CLOCK_SAMPLE_INVALID")
        probe_mono_seconds = (mono_ns - probe_start) / 1_000_000_000
        probe_wall_seconds = (wall_ns - probe_wall_start_ns) / 1_000_000_000
        if probe_mono_seconds > self.max_probe_seconds:
            raise ClockFault("CHRONY_PROBE_TOO_SLOW")
        probe_tolerance = self.max_clock_step_ms / 1000.0 + probe_mono_seconds * 100e-6
        if probe_wall_seconds <= 0:
            raise ClockFault("CLOCK_NOT_MONOTONIC")
        if abs(probe_wall_seconds - probe_mono_seconds) > probe_tolerance:
            raise ClockFault("CLOCK_DISCONTINUITY")

        try:
            stratum = int(tracking["stratum"])
            system_offset = abs(_number(tracking["system time"], "system time"))
            root_delay = _number(tracking["root delay"], "root delay")
            root_dispersion = _number(tracking["root dispersion"], "root dispersion")
            leap = tracking["leap status"].strip().lower()
            reference_id = tracking.get("reference id", "").upper()
        except (KeyError, ValueError) as exc:
            raise ClockFault("CHRONY_TRACKING_INCOMPLETE") from exc

        if leap != "normal" or stratum < 1 or stratum > self.max_stratum:
            raise ClockFault("CHRONY_NOT_SYNCHRONIZED")
        if not reference_id:
            raise ClockFault("CHRONY_TRACKING_INCOMPLETE")
        if "7F7F0101" in reference_id or "LOCL" in reference_id:
            raise ClockFault("CHRONY_LOCAL_REFERENCE_REJECTED")
        if root_delay < 0 or root_dispersion < 0:
            raise ClockFault("CHRONY_INVALID_ROOT_DISTANCE")

        source_id, _ = _selected_source(
            sources_output, self.approved_sources, self.max_source_age_seconds
        )
        _require_nts(authdata_output, source_id)

        system_offset_ms = system_offset * 1000.0
        root_dispersion_ms = root_dispersion * 1000.0
        # Chrony documents this absolute error bound:
        # |system-time offset| + root dispersion + 0.5 * root delay.
        uncertainty_ms = (system_offset + root_dispersion + 0.5 * root_delay) * 1000.0
        if system_offset_ms > self.max_system_offset_ms:
            raise ClockFault("CHRONY_SYSTEM_OFFSET_EXCEEDED")
        if root_dispersion_ms > self.max_root_dispersion_ms:
            raise ClockFault("CHRONY_ROOT_DISPERSION_EXCEEDED")
        if uncertainty_ms > self.max_uncertainty_ms:
            raise ClockFault("CHRONY_UNCERTAINTY_EXCEEDED")

        seconds, nanos = divmod(wall_ns, 1_000_000_000)
        wall_utc = datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=nanos // 1000)
        sample_id = hashlib.sha256(
            (source_id + "|" + str(wall_ns) + "|" + str(mono_ns)).encode("ascii")
        ).hexdigest()
        return ClockSample(wall_utc, mono_ns, source_id, uncertainty_ms, sample_id, True)

    def sample(self) -> ClockSample:
        with self._lock:
            return self._sample_locked()

    def _sample_locked(self) -> ClockSample:
        """Return one healthy sample; any fault latches until explicit recovery."""
        if self._fault_latched:
            raise ClockFault("CLOCK_FAULT_LATCHED")
        try:
            sample = self._read_healthy_sample()
            prior = self._last_sample
            if prior is not None:
                mono_delta = sample.monotonic_ns - prior.monotonic_ns
                wall_delta = (sample.wall_utc - prior.wall_utc).total_seconds()
                if mono_delta <= 0 or wall_delta <= 0:
                    raise ClockFault("CLOCK_NOT_MONOTONIC")
                mono_seconds = mono_delta / 1_000_000_000
                allowed = self.max_clock_step_ms / 1000.0 + mono_seconds * 100e-6
                if abs(wall_delta - mono_seconds) > allowed:
                    raise ClockFault("CLOCK_DISCONTINUITY")
            self._last_sample = sample
            return sample
        except ClockFault:
            self._fault_latched = True
            raise
        except Exception as exc:
            self._fault_latched = True
            raise ClockFault("CLOCK_PROVIDER_FAILURE") from exc

    def recover_after_verified_clock_health(self) -> ClockSample:
        with self._lock:
            return self._recover_after_verified_clock_health_locked()

    def _recover_after_verified_clock_health_locked(self) -> ClockSample:
        """Explicit operator/bootstrap recovery; never resets persisted replay state."""
        try:
            sample = self._read_healthy_sample()
        except ClockFault:
            self._fault_latched = True
            raise
        except Exception as exc:
            self._fault_latched = True
            raise ClockFault("CLOCK_PROVIDER_FAILURE") from exc
        prior = self._last_sample
        if prior is not None:
            if sample.wall_utc <= prior.wall_utc or sample.monotonic_ns <= prior.monotonic_ns:
                self._fault_latched = True
                raise ClockFault("CLOCK_RECOVERY_NOT_MONOTONIC")
        self._last_sample = sample
        self._fault_latched = False
        return sample


# The authority is installed once by the trusted host bootstrap. Request/evidence
# APIs do not accept a clock, clock sample, or timestamp from their callers.
_CLOCK_AUTHORITY = None
_CLOCK_AUTHORITY_LOCK = threading.Lock()


def _install_clock_authority(authority) -> None:
    global _CLOCK_AUTHORITY
    if not isinstance(authority, ChronyNTSClock):
        raise ClockFault("CLOCK_AUTHORITY_TYPE_INVALID")
    with _CLOCK_AUTHORITY_LOCK:
        if _CLOCK_AUTHORITY is not None:
            raise ClockFault("CLOCK_AUTHORITY_ALREADY_INSTALLED")
        _CLOCK_AUTHORITY = authority


def trusted_clock_sample() -> ClockSample:
    """Obtain and validate one sample from the process-installed host authority."""
    authority = _CLOCK_AUTHORITY
    if authority is None:
        raise ClockFault("CLOCK_AUTHORITY_NOT_CONFIGURED")
    try:
        sample = authority.sample()
        if not isinstance(sample, ClockSample):
            raise ClockFault("CLOCK_SAMPLE_TYPE_INVALID")
        if (not isinstance(sample.wall_utc, datetime)
                or sample.wall_utc.tzinfo is None
                or sample.wall_utc.utcoffset() != timezone.utc.utcoffset(sample.wall_utc)
                or type(sample.monotonic_ns) is not int
                or sample.monotonic_ns < 0
                or type(sample.source_id) is not str
                or not sample.source_id
                or (isinstance(authority, ChronyNTSClock) and sample.source_id not in authority.approved_sources)
                or type(sample.sample_id) is not str
                or len(sample.sample_id) != 64
                or any(char not in "0123456789abcdef" for char in sample.sample_id.lower())
                or type(sample.synchronized) is not bool
                or not sample.synchronized
                or type(sample.uncertainty_ms) not in (int, float)
                or not math.isfinite(sample.uncertainty_ms)
                or sample.uncertainty_ms < 0):
            raise ClockFault("CLOCK_SAMPLE_INVALID")
        return sample
    except ClockFault:
        raise
    except Exception as exc:
        raise ClockFault("CLOCK_AUTHORITY_FAILURE") from exc
