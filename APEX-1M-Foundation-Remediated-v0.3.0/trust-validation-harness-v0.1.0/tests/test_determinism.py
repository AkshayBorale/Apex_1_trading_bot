from harness.scenario_catalog import catalog, probe
from harness.models import Outcome

def test_catalog_outputs_are_repeatable_and_order_independent():
    cases=catalog()
    forward={c.test_id:probe(c) for c in cases}
    reverse={c.test_id:probe(c) for c in reversed(cases)}
    assert forward==reverse
    assert all(isinstance(value,Outcome) for value in forward.values())
