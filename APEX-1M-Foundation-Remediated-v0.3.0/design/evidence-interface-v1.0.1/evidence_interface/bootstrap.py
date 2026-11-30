"""Trusted host bootstrap for the evidence-interface clock authority."""
import os

from .clock import ChronyNTSClock, ClockFault, _install_clock_authority


def install_host_clock_from_environment() -> None:
    """Install the Chrony/NTS authority once during trusted service startup.

    APEX_TRUSTED_NTS_SOURCES must be a comma-separated allowlist copied from
    the reviewed host Chrony configuration. No default or guessed source list
    is accepted. This function must run before validation/recovery APIs are used.
    """
    raw = os.environ.get("APEX_TRUSTED_NTS_SOURCES")
    if not isinstance(raw, str) or not raw.strip():
        raise ClockFault("TRUSTED_NTS_SOURCE_ALLOWLIST_MISSING")
    sources = tuple(part.strip() for part in raw.split(","))
    if any(not source for source in sources) or len(set(sources)) != len(sources):
        raise ClockFault("TRUSTED_NTS_SOURCE_ALLOWLIST_INVALID")
    _install_clock_authority(ChronyNTSClock(approved_sources=sources))



def recover_host_clock_after_verified_health():
    """Explicit operator/bootstrap recovery after host time health is re-verified.

    This re-arms only the in-process clock adapter. It never resets replay
    watermarks, the database checkpoint, or the external monotonic anchor.
    """
    from .clock import _CLOCK_AUTHORITY
    if not isinstance(_CLOCK_AUTHORITY, ChronyNTSClock):
        raise ClockFault("CLOCK_AUTHORITY_NOT_CONFIGURED")
    return _CLOCK_AUTHORITY.recover_after_verified_clock_health()
