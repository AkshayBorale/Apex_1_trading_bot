"""Deterministic tests for the local Chrony/NTS host clock adapter."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from evidence_interface import clock as clock_module
from evidence_interface.clock import ChronyNTSClock, ClockFault


SOURCE = "1.ntp.ubuntu.com"
TRACKING = """Reference ID    : CB00710F (1.ntp.ubuntu.com)
Stratum         : 3
System time     : 0.000006523 seconds slow of NTP time
Root delay      : 0.013639022 seconds
Root dispersion : 0.001100737 seconds
Leap status     : Normal
"""
SOURCES = """MS Name/IP address         Stratum Poll Reach LastRx Last sample
===============================================================================
^* 1.ntp.ubuntu.com               2   6   377    15   -10us[ -12us] +/-  2ms
"""
AUTHDATA = """Name/IP address             Mode KeyID Type KLen Last Atmp NAK Cook CLen
===============================================================================
1.ntp.ubuntu.com              NTS     6   30  128  14d    0   0    8   64
"""


class FakeChrony:
    def __init__(self, *, tracking=TRACKING, sources=SOURCES, authdata=AUTHDATA):
        self.outputs = {"tracking": tracking, "sources": sources, "authdata": authdata}
        self.calls = []

    def __call__(self, args, **kwargs):
        command = args[-1]
        self.calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=self.outputs[command], stderr="")


def build_clock(monkeypatch, fake, wall_values=None, mono_values=None):
    wall_values = iter(wall_values or [1_767_600_000_000_000_000 + 1_000_000_000 * i for i in range(20)])
    mono_values = iter(mono_values or [1_000_000_000 * i for i in range(10)])
    monkeypatch.setattr(clock_module.subprocess, "run", fake)
    monkeypatch.setattr(clock_module.time, "time_ns", lambda: next(wall_values))
    monkeypatch.setattr(clock_module.time, "monotonic_ns", lambda: next(mono_values))
    return ChronyNTSClock(approved_sources={SOURCE})


def test_healthy_nts_source_returns_bounded_sample_and_uses_loopback_only(monkeypatch):
    fake = FakeChrony()
    clock = build_clock(monkeypatch, fake)
    sample = clock.sample()
    assert sample.synchronized is True
    assert sample.source_id == SOURCE
    assert sample.uncertainty_ms < 20
    assert len(sample.sample_id) == 64
    assert all(call[0][2] == "127.0.0.1" for call in fake.calls)
    assert [call[0][-1] for call in fake.calls] == ["tracking", "sources", "authdata"]


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"tracking": TRACKING.replace("Normal", "Not synchronised")}, "CHRONY_NOT_SYNCHRONIZED"),
        ({"tracking": TRACKING.replace("Stratum         : 3", "Stratum         : 8")}, "CHRONY_NOT_SYNCHRONIZED"),
        ({"tracking": TRACKING.replace("0.013639022", "9.013639022")}, "CHRONY_UNCERTAINTY_EXCEEDED"),
        ({"tracking": TRACKING.replace("CB00710F", "7F7F0101")}, "CHRONY_LOCAL_REFERENCE_REJECTED"),
        ({"sources": SOURCES.replace("1.ntp.ubuntu.com", "unapproved.example")}, "CHRONY_SOURCE_NOT_APPROVED"),
        ({"sources": SOURCES.replace("377", "000")}, "CHRONY_SOURCE_STALE_OR_UNREACHABLE"),
        ({"sources": SOURCES.replace("15   -10us", "3m  -10us")}, "CHRONY_SOURCE_STALE_OR_UNREACHABLE"),
        ({"tracking": TRACKING.replace("0.000006523", "1.000006523")}, "CHRONY_SYSTEM_OFFSET_EXCEEDED"),
        ({"authdata": AUTHDATA.replace("NTS", "-")}, "CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"),
        ({"authdata": AUTHDATA.replace("8   64", "0   64")}, "CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"),
        ({"authdata": AUTHDATA.replace("0   0    8", "0   1    8")}, "CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"),
    ],
)
def test_unhealthy_or_untrusted_chrony_state_fails_closed(monkeypatch, changes, reason):
    fake = FakeChrony()
    fake.outputs.update(changes)
    clock = build_clock(monkeypatch, fake)
    with pytest.raises(ClockFault, match=reason):
        clock.sample()


def test_missing_selected_source_fails_closed(monkeypatch):
    clock = build_clock(monkeypatch, FakeChrony(sources=SOURCES.replace("^*", "^?")))
    with pytest.raises(ClockFault, match="CHRONY_SELECTED_SOURCE_AMBIGUOUS"):
        clock.sample()

def test_selected_source_row_with_too_few_columns_fails_closed(monkeypatch):
    malformed = "MS Name/IP address Stratum Poll Reach LastRx Last sample\n^* 1.ntp.ubuntu.com"
    clock = build_clock(monkeypatch, FakeChrony(sources=malformed))
    with pytest.raises(ClockFault, match="CHRONY_INVALID_SELECTED_SOURCE"):
        clock.sample()


def test_selected_source_last_rx_accepts_documented_seconds_and_minute_units(monkeypatch):
    for last_rx in ("15", "2m"):
        sources = SOURCES.replace("15   -10us", last_rx + "   -10us")
        clock = build_clock(monkeypatch, FakeChrony(sources=sources))
        assert clock.sample().source_id == SOURCE


def test_authdata_missing_selected_source_fails_closed(monkeypatch):
    authdata = AUTHDATA.replace(SOURCE, "other.ntp.ubuntu.com")
    clock = build_clock(monkeypatch, FakeChrony(authdata=authdata))
    with pytest.raises(ClockFault, match="CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"):
        clock.sample()


def test_unknown_last_rx_unit_fails_closed(monkeypatch):
    sources = SOURCES.replace("15   -10us", "15w   -10us")
    clock = build_clock(monkeypatch, FakeChrony(sources=sources))
    with pytest.raises(ClockFault, match="CHRONY_INVALID_SOURCE_AGE"):
        clock.sample()


def test_authdata_requires_exactly_one_complete_row_for_selected_source(monkeypatch):
    short = "Name/IP address Mode KeyID Type KLen Last Atmp NAK Cook CLen\n" + SOURCE + " NTS"
    clock = build_clock(monkeypatch, FakeChrony(authdata=short))
    with pytest.raises(ClockFault, match="CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"):
        clock.sample()

    # The parser must reject unrecognized trailing fields rather than
    # silently accepting a schema it does not understand.
    extended = AUTHDATA.rstrip() + " EXTRA\\n"
    clock = build_clock(monkeypatch, FakeChrony(authdata=extended))
    with pytest.raises(ClockFault, match="CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"):
        clock.sample()

    duplicate = AUTHDATA + SOURCE + " NTS 6 30 128 14d 0 0 8 64\\n"
    clock = build_clock(monkeypatch, FakeChrony(authdata=duplicate))
    with pytest.raises(ClockFault, match="CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"):
        clock.sample()


@pytest.mark.parametrize(
    "authdata",
    [
        AUTHDATA.replace("NTS     6   30  128", "NTS     6    1  128"),
        AUTHDATA.replace("NTS     6   30  128", "NTS     6   15  128"),
        AUTHDATA.replace("NTS     6   30  128", "NTS     6   15  256").replace("8   64", "7   64"),
        AUTHDATA.replace("14d    0", "14d   -1"),
        AUTHDATA.replace("14d    0", "14d    2"),
        AUTHDATA.replace("14d    0", "-      0"),
        AUTHDATA.replace("8   64", "7   64"),
        AUTHDATA.replace("8   64", "8    0"),
    ],
)
def test_nts_authdata_rejects_non_aead_invalid_key_and_unhealthy_cookie_state(monkeypatch, authdata):
    clock = build_clock(monkeypatch, FakeChrony(authdata=authdata))
    with pytest.raises(ClockFault, match="CHRONY_SELECTED_SOURCE_NOT_NTS_AUTHENTICATED"):
        clock.sample()


def test_nts_aead_type_15_requires_256_bit_key_and_is_accepted(monkeypatch):
    authdata = AUTHDATA.replace("NTS     6   30  128", "NTS     0   15  256")
    clock = build_clock(monkeypatch, FakeChrony(authdata=authdata))
    assert clock.sample().source_id == SOURCE


def test_nts_key_establishment_attempt_count_one_is_allowed(monkeypatch):
    authdata = AUTHDATA.replace("14d    0   0    8", "14d    1   0    8")
    clock = build_clock(monkeypatch, FakeChrony(authdata=authdata))
    assert clock.sample().source_id == SOURCE




def test_wall_clock_discontinuity_latches_until_explicit_recovery(monkeypatch):
    fake = FakeChrony()
    wall = [
        1_767_600_000_000_000_000, 1_767_600_001_000_000_000,
        1_767_600_001_000_000_000, 1_767_600_011_000_000_000,
        1_767_600_002_000_000_000, 1_767_600_003_000_000_000,
        1_767_600_003_500_000_000, 1_767_600_004_000_000_000,
    ]
    mono = [1_000_000_000, 2_000_000_000, 3_000_000_000, 4_000_000_000,
            5_000_000_000, 6_000_000_000, 6_500_000_000, 7_000_000_000]
    clock = build_clock(monkeypatch, fake, wall_values=wall, mono_values=mono)
    clock.sample()
    with pytest.raises(ClockFault, match="CLOCK_DISCONTINUITY"):
        clock.sample()
    with pytest.raises(ClockFault, match="CLOCK_FAULT_LATCHED"):
        clock.sample()
    recovered = clock.recover_after_verified_clock_health()
    assert recovered.wall_utc.timestamp() > 1_767_600_000
    assert clock.sample().wall_utc == recovered.wall_utc + timedelta(seconds=1)


def test_unapproved_source_allowlist_is_rejected_at_construction():
    with pytest.raises(ValueError, match="allowlist"):
        ChronyNTSClock(approved_sources=set())
    with pytest.raises(ValueError, match="allowlist"):
        ChronyNTSClock(approved_sources=SOURCE)


def test_clock_provider_cannot_be_injected_through_public_constructor():
    import inspect
    parameters = inspect.signature(ChronyNTSClock).parameters
    assert "command_runner" not in parameters
    assert "wall_time_ns" not in parameters
    assert "monotonic_ns" not in parameters
    assert "chronyc_path" not in parameters


def test_chrony_command_failure_fails_closed_and_latches(monkeypatch):
    class FailedChrony(FakeChrony):
        def __call__(self, args, **kwargs):
            if args[-1] == "authdata":
                return SimpleNamespace(returncode=1, stdout="", stderr="not authorized")
            return super().__call__(args, **kwargs)

    clock = build_clock(monkeypatch, FailedChrony())
    with pytest.raises(ClockFault, match="CHRONY_COMMAND_FAILED_AUTHDATA"):
        clock.sample()
    with pytest.raises(ClockFault, match="CLOCK_FAULT_LATCHED"):
        clock.sample()



def test_host_bootstrap_requires_explicit_allowlist_and_installs_once(monkeypatch):
    from evidence_interface import clock as clock_module
    from evidence_interface.bootstrap import install_host_clock_from_environment

    monkeypatch.setattr(clock_module, "_CLOCK_AUTHORITY", None)
    monkeypatch.delenv("APEX_TRUSTED_NTS_SOURCES", raising=False)
    with pytest.raises(ClockFault, match="TRUSTED_NTS_SOURCE_ALLOWLIST_MISSING"):
        install_host_clock_from_environment()

    monkeypatch.setenv("APEX_TRUSTED_NTS_SOURCES", SOURCE + ",," + SOURCE)
    with pytest.raises(ClockFault, match="TRUSTED_NTS_SOURCE_ALLOWLIST_INVALID"):
        install_host_clock_from_environment()

    monkeypatch.setenv("APEX_TRUSTED_NTS_SOURCES", SOURCE)
    install_host_clock_from_environment()
    assert isinstance(clock_module._CLOCK_AUTHORITY, ChronyNTSClock)
    with pytest.raises(ClockFault, match="CLOCK_AUTHORITY_ALREADY_INSTALLED"):
        install_host_clock_from_environment()



def test_nts_first_key_id_zero_is_valid_when_authentication_state_is_healthy(monkeypatch):
    authdata = AUTHDATA.replace("NTS     6", "NTS     0")
    clock = build_clock(monkeypatch, FakeChrony(authdata=authdata))
    sample = clock.sample()
    assert sample.source_id == SOURCE



def test_host_clock_recovery_requires_a_fresh_healthy_chrony_sample(monkeypatch):
    from evidence_interface import clock as clock_module
    from evidence_interface.bootstrap import recover_host_clock_after_verified_health

    clock = build_clock(monkeypatch, FakeChrony())
    first = clock.sample()
    clock._fault_latched = True
    monkeypatch.setattr(clock_module, "_CLOCK_AUTHORITY", clock)
    recovered = recover_host_clock_after_verified_health()
    assert recovered.wall_utc > first.wall_utc
    assert clock._fault_latched is False
    assert clock.sample().wall_utc > recovered.wall_utc
