from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import CostSchedule
from app.simulation.reporting import render_markdown, summarize, write_json
from tests.simulation.support import approval, default_metadata, make_signal, mid_bar
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def result_with_one_win():
    signal = make_signal()
    bars = (
        mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar("XAUUSD", START, D("2000"), D("2001"), D("1999"), D("2000")),
        mid_bar("XAUUSD", START + timedelta(minutes=1), D("2010"), D("2021"),
                D("2009"), D("2020")),
    )
    return TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"), ZERO_COST,
    )


def test_machine_report_contains_required_sections_and_cost_tiers():
    data = summarize(result_with_one_win())
    for key in ("signals_received", "rejected", "entries", "resolved", "unresolved",
                "wins", "losses", "gross", "spread_adjusted", "fully_adjusted",
                "max_drawdown_r", "max_consecutive_losses", "by_symbol",
                "by_strategy", "by_regime", "by_grade", "cost_sensitivity",
                "cost_status", "approximate_mid_only_trades", "result_digest"):
        assert key in data
    assert data["label"].startswith("SYNTHETIC")
    assert data["fully_adjusted"]["available"] is False
    assert data["fully_adjusted_limitation"]


def test_machine_report_includes_per_trade_r_multiples():
    data = summarize(result_with_one_win())
    assert len(data["trades"]) == 1
    trade = data["trades"][0]
    assert trade["spread_adjusted_r"] == "2"
    assert trade["gross_r"] == "2"
    assert trade["result"] == "TARGET"


def test_write_json_is_deterministic(tmp_path):
    result = result_with_one_win()
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    write_json(result, first)
    write_json(result, second)
    assert first.read_bytes() == second.read_bytes()
    payload = json.loads(first.read_text())
    assert payload["result_digest"] == result.digest()


def test_markdown_discloses_synthetic_status_and_cost_limitations():
    text = render_markdown(result_with_one_win())
    assert "SYNTHETIC / HYPOTHETICAL" in text
    assert "not evidence of profitability" in text
    assert "Fully adjusted available: **False**" in text
    assert "Cost sensitivity" in text
    assert "By symbol" in text and "By strategy" in text
    assert "By regime" in text and "By grade" in text
