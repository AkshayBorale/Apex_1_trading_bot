"""Confirms the v0.1.1 scenario registry is retained alongside the original tests."""
from harness.scenario_catalog import SCENARIOS

def test_v011_mandatory_ids_remain_registered():
    ids={scenario.scenario_id for scenario in SCENARIOS}
    assert {"B15","B33","D04_v011","E08","H12","HED01","NET01","COST01","SEQ01"}<=ids
