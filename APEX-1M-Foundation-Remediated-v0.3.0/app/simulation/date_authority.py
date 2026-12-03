"""SHADOW_SIM-only synthetic date authority.

Provides an isolated synthetic-date mechanism for offline SHADOW_SIM testing
and simulation. Simulation state is written to a dedicated simulation database
(apex-1m-sim.db) that is structurally separate from the production database
(apex-1m.db). A simulation-created state must not silently become valid
production risk state, and production risk evaluation cannot consume
simulation-only date state as verified broker state.

Production date advancement remains fail-closed until B-17 is resolved.
"""

from pathlib import Path

from ..db import (
    TEST_ONLY_SYNTHETIC_DATE_AUTHORITY,
    BrokerDateAuthority,
    DB_ROLE_SHADOW_SIM,
    _update_daily_equity_only_core,
)

SIM_DB_FILENAME = "apex-1m-sim.db"


def _get_sim_db_path() -> str:
    """Return absolute path to the SHADOW_SIM simulation database."""
    db_dir = Path.home() / "apex-1m" / "state"
    db_dir.mkdir(parents=True, exist_ok=True)
    return str(db_dir / SIM_DB_FILENAME)


def sim_update_daily_equity_only(broker_date: str, current_equity: float,
                                 apex_floating_pnl: float, locked: bool,
                                 reason: str, db_path: str = None,
                                 account_day_start_equity: float = None,
                                 apex_day_start_equity: float = None,
                                 date_authority: BrokerDateAuthority = None) -> None:
    """SHADOW_SIM-only equity/date update.

    Accepts test_only_synthetic date authority for offline simulation. Writes
    to the simulation database by default, which is structurally separate from
    the production database. Synthetic state cannot be mistaken for production
    risk state because it never touches the production database path.

    Any new-day initialization or rollover requires a
    BrokerDateAuthority with trust_origin == "test_only_synthetic". All other
    origins (including broker_timestamp, which B-17 leaves unresolved) are
    rejected.
    """
    return _update_daily_equity_only_core(
        db_path or _get_sim_db_path(), broker_date, current_equity,
        apex_floating_pnl, locked, reason,
        account_day_start_equity, apex_day_start_equity, date_authority,
        allow_synthetic=True,
        expected_role=DB_ROLE_SHADOW_SIM,
    )


__all__ = ["sim_update_daily_equity_only", "_get_sim_db_path",
           "TEST_ONLY_SYNTHETIC_DATE_AUTHORITY", "BrokerDateAuthority"]
