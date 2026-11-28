"""SIM-06 / SIM-07 v1.0.3 regression and adversarial matrix.

Every test drives the public ``TradeSimulationEngine.run`` flow (or the public
reporting surface) with deterministic, offline fixtures.  Nothing here contacts
a broker, a database, a network or a wall clock.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import (
    ApprovalOrigin,
    GapClassification,
    RejectionCode,
    TradeResult,
)
from app.simulation.models import (
    CostSchedule,
    DataGap,
    MissingApprovalOrigin,
    RiskApproval,
    SimulationConfig,
)
from app.simulation.reporting import render_markdown, summarize, write_json
from app.simulation.risk import approval_from_decision
from tests.simulation.support import (
    approval,
    decision,
    default_metadata,
    make_signal,
    mid_bar,
)

D = Decimal
UTC = timezone.utc
T0 = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def _bar(offset: int, open_: str, high: str, low: str, close: str,
         t0: datetime = T0):
    return mid_bar("XAUUSD", t0 + timedelta(minutes=offset),
                   D(open_), D(high), D(low), D(close))


def _long_signal(evaluation: datetime = T0, signal_id: str = None,
                 target: str = "2020"):
    return make_signal(evaluation=evaluation, entry=D("2000"), stop=D("1990"),
                       target=D(target), signal_id=signal_id)


def _run(signals, bars, *, approvals=None, equity: str = "10000",
         calendar=None, config=None, schedule=ZERO_COST):
    if approvals is None:
        approvals = {item.signal_id: approval(item, equity=D(equity))
                     for item in signals}
    return TradeSimulationEngine(config).run(
        list(signals), {"XAUUSD": tuple(bars)}, {"XAUUSD": default_metadata()},
        approvals, D(equity), schedule, market_calendar=calendar,
    )


def _gap_feed(pre_gap_closes=("2000", "2002"),
              post_gap=("2025", "2030", "2020", "2025"),
              post_offset: int = 4):
    """Entry at T0, valid forward bars, then one missing M1 interval."""
    bars = [_bar(0, "2000", "2005", "1999", "2000")]
    for index, close in enumerate(pre_gap_closes, start=1):
        bars.append(_bar(index, "2000", "2005", "1999", close))
    bars.append(_bar(post_offset, *post_gap))
    return bars


class _Calendar:
    """Deterministic test calendar; explicitly labelled synthetic metadata."""

    source = "TEST_TRUSTED_CALENDAR"

    def __init__(self, *, closed: bool = True, covers: bool = True,
                 raises: bool = False, source: str = None):
        self._closed = closed
        self._covers = covers
        self._raises = raises
        if source is not None:
            self.source = source

    def covers(self, start, end):
        if self._raises:
            raise RuntimeError("calendar unavailable")
        return self._covers

    def is_closed(self, start, end):
        if self._raises:
            raise RuntimeError("calendar unavailable")
        return self._closed


# ─────────────────────────────────────────────────────────────────────────────
# SIM-06: missing M1 intervals must never fabricate a stop, target or exit
# ─────────────────────────────────────────────────────────────────────────────

def test_sim06_missing_m1_before_take_profit_is_data_gap_not_target():
    signal = _long_signal()
    result = _run([signal], _gap_feed(post_gap=("2025", "2030", "2020", "2025")))
    trade = result.trades[0]
    assert trade.result is TradeResult.DATA_GAP
    assert trade.result is not TradeResult.TARGET
    assert trade.exit_price is None
    assert result.resolved_trades == ()


def test_sim06_missing_m1_before_stop_loss_is_data_gap_not_stop():
    signal = _long_signal()
    result = _run([signal], _gap_feed(post_gap=("1975", "1980", "1970", "1975")))
    trade = result.trades[0]
    assert trade.result is TradeResult.DATA_GAP
    assert trade.result is not TradeResult.STOP
    assert trade.exit_price is None


def test_sim06_gap_where_stop_and_target_were_both_possible_is_unresolved():
    signal = _long_signal()
    result = _run([signal], _gap_feed(post_gap=("2025", "2030", "1970", "2025")))
    trade = result.trades[0]
    assert trade.result is TradeResult.DATA_GAP
    assert trade.exit_price is None
    assert trade.gap.missing_candle_count == 1


def test_sim06_last_valid_pre_gap_candle_is_preserved():
    signal = _long_signal()
    result = _run([signal], _gap_feed(pre_gap_closes=("2001", "2002", "2003"),
                                      post_offset=5))
    trade = result.trades[0]
    assert trade.gap.last_valid_bar is not None
    assert trade.gap.last_valid_candle_timestamp == T0 + timedelta(minutes=3)
    assert trade.last_price == D("2003")
    assert trade.gap.last_valid_bar.mid.close == D("2003")
    assert trade.gap.last_valid_bar.source_provenance == ("SIMULATION_TEST",)


def test_sim06_first_post_gap_candle_is_not_the_exit_or_last_valid_mark():
    signal = _long_signal()
    result = _run([signal], _gap_feed(post_gap=("2025", "2030", "2020", "2025")))
    trade = result.trades[0]
    post_gap = trade.gap.first_post_gap_bar
    assert post_gap is not None
    assert post_gap.mid.close == D("2025")
    assert trade.gap.last_valid_bar.mid.close == D("2002")
    assert trade.last_price == D("2002")
    assert trade.exit_price is None
    assert trade.exit_time is None
    event = next(item for item in result.events
                 if item.event_type.value == "EXIT_DATA_GAP")
    assert event.price == D("2002")


def test_sim06_multiple_valid_candles_preserve_the_latest_one():
    signal = _long_signal()
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2005", "1999", "2001"),
        _bar(2, "2000", "2005", "1999", "2002"),
        _bar(3, "2000", "2005", "1999", "2003"),
        _bar(5, "2025", "2030", "2020", "2025"),
    ]
    trade = _run([signal], bars).trades[0]
    assert trade.gap.last_valid_candle_timestamp == T0 + timedelta(minutes=3)
    assert trade.last_price == D("2003")
    assert trade.gap.expected_next_timestamp == T0 + timedelta(minutes=4)
    assert trade.gap.first_post_gap_timestamp == T0 + timedelta(minutes=5)


def test_sim06_multiple_gaps_are_detected_and_represented():
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2001", "1999", "2000"),
        _bar(3, "2000", "2001", "1999", "2000"),
        _bar(4, "2000", "2001", "1999", "2000"),
        _bar(6, "2000", "2001", "1999", "2000"),
    ]
    gaps = TradeSimulationEngine().detect_gaps(bars)
    assert len(gaps) == 2
    assert [item.missing_candle_count for item in gaps] == [1, 1]
    assert [item.classification for item in gaps] == [
        GapClassification.INTERNAL_DATA_GAP,
        GapClassification.INTERNAL_DATA_GAP,
    ]
    assert [item.last_valid_candle_timestamp for item in gaps] == [
        T0 + timedelta(minutes=1), T0 + timedelta(minutes=4)]
    assert [item.first_post_gap_timestamp for item in gaps] == [
        T0 + timedelta(minutes=3), T0 + timedelta(minutes=6)]
    assert gaps[0].data_source == "SIMULATION_TEST"
    assert gaps[0].source_provenance == ("SIMULATION_TEST",)


def test_sim06_gap_spanning_utc_midnight_is_structured_and_keeps_slot():
    t0 = datetime(2026, 1, 6, 23, 58, tzinfo=UTC)
    bars = [
        _bar(0, "2000", "2001", "1999", "2000", t0),
        _bar(1, "2000", "2001", "1999", "2000", t0),
        _bar(3, "2000", "2001", "1999", "2000", t0),
        _bar(7, "2000", "2001", "1999", "2000", t0),
    ]
    first = _long_signal(t0, signal_id="SIG_MIDNIGHT_GAP")
    second = _long_signal(t0 + timedelta(minutes=7), signal_id="SIG_AFTER")
    result = _run([first, second], bars)
    trade = result.trades[0]
    assert trade.result is TradeResult.DATA_GAP
    assert trade.gap.last_valid_candle_timestamp == t0 + timedelta(minutes=1)
    assert trade.gap.expected_next_timestamp == t0 + timedelta(minutes=2)
    assert trade.gap.first_post_gap_timestamp == t0 + timedelta(minutes=3)
    assert trade.gap.missing_candle_count == 1
    assert trade.gap.gap_duration == timedelta(minutes=1)
    assert result.final_equity == D("10000")
    assert result.rejections[0].reason is RejectionCode.POSITION_ALREADY_OPEN


def test_sim06_incomplete_future_coverage_is_distinct_from_internal_gap():
    signal = _long_signal()
    partial = _run([signal], [_bar(0, "2000", "2001", "1999", "2000"),
                              _bar(1, "2000", "2006", "1999", "2005")])
    trade = partial.trades[0]
    assert trade.result is TradeResult.OPEN
    assert trade.gap.classification is GapClassification.INCOMPLETE_FUTURE_COVERAGE
    assert trade.gap.first_post_gap_timestamp is None
    assert trade.gap.missing_candle_count is None
    assert trade.gap.gap_duration is None

    internal = _run([signal], _gap_feed())
    assert internal.trades[0].result is TradeResult.DATA_GAP
    assert internal.trades[0].gap.classification is GapClassification.INTERNAL_DATA_GAP
    assert internal.trades[0].gap.first_post_gap_timestamp is not None


def test_sim06_known_market_closure_uses_trusted_calendar_metadata():
    signal = _long_signal()
    result = _run([signal], _gap_feed(), calendar=_Calendar(closed=True))
    trade = result.trades[0]
    assert trade.result is TradeResult.DATA_GAP
    assert trade.gap.classification is GapClassification.KNOWN_MARKET_CLOSURE
    assert trade.gap.calendar_source == "TEST_TRUSTED_CALENDAR"
    assert trade.exit_price is None
    assert result.final_equity == D("10000")


def test_sim06_unknown_closure_is_never_silently_assumed():
    signal = _long_signal()
    no_calendar = _run([signal], _gap_feed()).trades[0]
    assert no_calendar.gap.classification is GapClassification.INTERNAL_DATA_GAP
    assert no_calendar.gap.classification is not GapClassification.KNOWN_MARKET_CLOSURE
    assert no_calendar.gap.calendar_source is None
    assert "not a market closure" in no_calendar.gap.reason

    open_calendar = _run([signal], _gap_feed(),
                         calendar=_Calendar(closed=False)).trades[0]
    assert open_calendar.gap.classification is GapClassification.INTERNAL_DATA_GAP
    assert open_calendar.gap.calendar_source == "TEST_TRUSTED_CALENDAR"

    uncovered = _run([signal], _gap_feed(),
                     calendar=_Calendar(covers=False)).trades[0]
    assert uncovered.gap.classification is GapClassification.UNKNOWN_INTERVAL

    failing = _run([signal], _gap_feed(),
                   calendar=_Calendar(raises=True)).trades[0]
    assert failing.gap.classification is GapClassification.UNKNOWN_INTERVAL
    assert "closure is not assumed" in failing.gap.reason


def test_sim06_calendar_without_trusted_source_is_rejected():
    signal = _long_signal()
    with pytest.raises(ValueError):
        _run([signal], _gap_feed(), calendar=_Calendar(source=""))


def test_sim06_unresolved_trade_remains_in_reports_with_gap_evidence():
    signal = _long_signal()
    result = _run([signal], _gap_feed())
    data = summarize(result)
    assert data["resolved"] == 0
    assert data["unresolved"] == 1
    assert data["wins"] == 0 and data["losses"] == 0
    item = data["unresolved_trades"][0]
    assert item["result"] == "DATA_GAP"
    assert item["classification"] == "INTERNAL_DATA_GAP"
    assert item["exit_time"] is None
    assert item["exit_price"] is None
    assert item["last_price"] == "2002"
    assert item["missing_candle_count"] == 1
    assert item["last_valid_candle_timestamp"] == (T0 + timedelta(minutes=2)).isoformat()
    assert item["expected_next_timestamp"] == (T0 + timedelta(minutes=3)).isoformat()
    assert item["first_post_gap_timestamp"] == (T0 + timedelta(minutes=4)).isoformat()
    assert item["gap"]["classification"] == "INTERNAL_DATA_GAP"
    assert data["trades"][0]["resolved"] is False
    assert data["trades"][0]["exit_price"] is None
    assert data["trades"][0]["last_price"] == "2002"
    text = render_markdown(result)
    assert "Unresolved positions" in text
    assert "excluded from win/loss" in text
    assert "INTERNAL_DATA_GAP" in text


def test_sim06_unresolved_trade_continues_to_occupy_the_one_position_slot():
    first = _long_signal(T0, signal_id="SIG_FIRST")
    second = _long_signal(T0 + timedelta(minutes=1), signal_id="SIG_SECOND")
    result = _run([first, second], _gap_feed())
    assert len(result.trades) == 1
    assert result.trades[0].result is TradeResult.DATA_GAP
    assert [item.reason for item in result.rejections] == [
        RejectionCode.POSITION_ALREADY_OPEN]


def test_sim06_unresolved_trade_creates_no_realised_pnl_or_equity_change():
    signal = _long_signal()
    result = _run([signal], _gap_feed())
    trade = result.trades[0]
    assert result.final_equity == D("10000")
    assert trade.gross_pnl == D("0")
    assert trade.spread_adjusted_pnl == D("0")
    assert trade.spread_cost == D("0")
    assert trade.unrealised_pnl == D("2")
    assert trade.unrealised_r == D("0.2")
    assert result.resolved_trades == ()


def test_sim06_unresolved_trades_are_excluded_from_resolved_metrics():
    first = _long_signal(T0, signal_id="SIG_WIN")
    second = make_signal(evaluation=T0 + timedelta(minutes=5), entry=D("2000"),
                         stop=D("1990"), target=D("2020"),
                         signal_id="SIG_GAP")
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2021", "1999", "2020"),
        _bar(5, "2000", "2001", "1999", "2000"),
        _bar(7, "2025", "2030", "2020", "2025"),
    ]
    approvals = {
        first.signal_id: approval(first, equity=D("10000")),
        second.signal_id: approval(second, equity=D("10020"),
                                   approved_at=T0 + timedelta(minutes=5)),
    }
    result = _run([first, second], bars, approvals=approvals)
    assert [item.result for item in result.trades] == [
        TradeResult.TARGET, TradeResult.DATA_GAP]
    assert result.final_equity == D("10020")
    data = summarize(result)
    assert data["resolved"] == 1
    assert data["unresolved"] == 1
    assert data["wins"] == 1
    assert data["losses"] == 0
    assert data["spread_adjusted"]["expectancy_r"] == "2"
    assert data["spread_adjusted"]["profit_factor"] is None
    assert data["by_symbol"]["XAUUSD"]["trades"] == 1
    assert data["max_consecutive_losses"] == 0
    assert data["unresolved_trades"][0]["signal_id"] == second.signal_id


def test_sim06_completed_trade_before_a_later_gap_remains_completed():
    first = _long_signal(T0, signal_id="SIG_WIN")
    second = make_signal(evaluation=T0 + timedelta(minutes=5), entry=D("2000"),
                         stop=D("1990"), target=D("2020"),
                         signal_id="SIG_GAP")
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2021", "1999", "2020"),
        _bar(5, "2000", "2001", "1999", "2000"),
        _bar(7, "2025", "2030", "2020", "2025"),
    ]
    approvals = {
        first.signal_id: approval(first, equity=D("10000")),
        second.signal_id: approval(second, equity=D("10020"),
                                   approved_at=T0 + timedelta(minutes=5)),
    }
    result = _run([first, second], bars, approvals=approvals)
    assert result.trades[0].result is TradeResult.TARGET
    assert result.trades[0].resolved is True
    assert result.trades[1].result is TradeResult.DATA_GAP
    assert result.trades[1].gap.last_valid_bar.start_time == T0 + timedelta(minutes=5)
    assert result.final_equity == D("10020")


def test_sim06_duplicate_and_out_of_order_candles_are_rejected_safely():
    signal = _long_signal()
    bar = _bar(0, "2000", "2001", "1999", "2000")
    with pytest.raises(ValueError):
        _run([signal], [bar, bar])
    with pytest.raises(ValueError):
        _run([signal], [bar, _bar(1, "2000", "2001", "1999", "2000"), bar])
    with pytest.raises(ValueError):
        TradeSimulationEngine().detect_gaps([bar, bar])
    with pytest.raises(ValueError):
        TradeSimulationEngine().detect_gaps(
            [_bar(1, "2000", "2001", "1999", "2000"), bar])


def test_sim06_post_gap_price_never_leaks_into_a_realised_exit_field():
    signal = _long_signal()
    result = _run([signal], _gap_feed(post_gap=("2025", "2030", "2020", "2025")))
    trade = result.trades[0]
    data = summarize(result)
    event = next(item for item in result.events
                 if item.event_type.value == "EXIT_DATA_GAP")
    assert trade.exit_price is None
    assert trade.exit_time is None
    assert trade.last_price == D("2002")
    assert trade.unrealised_pnl == D("2")
    assert event.price == D("2002")
    assert data["trades"][0]["exit_price"] is None
    assert data["trades"][0]["last_price"] == "2002"
    assert data["unresolved_trades"][0]["exit_price"] is None
    assert data["unresolved_trades"][0]["last_price"] == "2002"
    assert trade.gap.first_post_gap_bar.mid.close == D("2025")
    assert trade.gap.last_valid_bar.mid.close == D("2002")


def test_sim06_open_trade_reports_the_final_feed_bar_not_the_entry_bar():
    signal = make_signal(evaluation=T0, entry=D("2000"), stop=D("1990"),
                         target=D("2040"))
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2011", "1999", "2010"),
        _bar(2, "2010", "2016", "2009", "2015"),
    ]
    trade = _run([signal], bars).trades[0]
    assert trade.result is TradeResult.OPEN
    assert trade.last_price == D("2015")
    assert trade.unrealised_pnl == D("15")
    assert trade.gap.classification is GapClassification.INCOMPLETE_FUTURE_COVERAGE


def test_sim06_expiry_before_a_later_gap_still_resolves():
    signal = make_signal(evaluation=T0, entry=D("2000"), stop=D("1990"),
                         target=D("2040"))
    config = SimulationConfig(max_holding_minutes=2)
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2001", "1999", "2000"),
        _bar(2, "2000", "2001", "1999", "2000"),
        _bar(4, "2025", "2030", "2020", "2025"),
    ]
    trade = _run([signal], bars, config=config).trades[0]
    assert trade.result is TradeResult.EXPIRY
    assert trade.exit_time == T0 + timedelta(minutes=2)
    assert trade.gap is None


def test_sim06_expiry_inside_a_gap_is_conservatively_unresolved():
    signal = make_signal(evaluation=T0, entry=D("2000"), stop=D("1990"),
                         target=D("2040"))
    config = SimulationConfig(max_holding_minutes=2)
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2001", "1999", "2000"),
        _bar(3, "2025", "2030", "2020", "2025"),
    ]
    trade = _run([signal], bars, config=config).trades[0]
    assert trade.result is TradeResult.DATA_GAP
    assert trade.exit_price is None
    assert trade.gap.classification is GapClassification.INTERNAL_DATA_GAP


def test_sim06_minimum_risk_boundary_and_no_recovery_sizing():
    signal = _long_signal()
    result = _run([signal], _gap_feed(),
                  approvals={signal.signal_id: approval(signal, volume=D("0.05"))})
    trade = result.trades[0]
    assert trade.volume == D("0.05")
    assert trade.risk_amount == D("50")
    assert trade.result is TradeResult.DATA_GAP


# ─────────────────────────────────────────────────────────────────────────────
# SIM-07: approval origin must be explicit and must survive serialization
# ─────────────────────────────────────────────────────────────────────────────

def test_sim07_missing_null_empty_and_invalid_origins_are_rejected_at_construction():
    with pytest.raises(MissingApprovalOrigin):
        RiskApproval(signal_id="sig1", decision=decision(), volume=D("0.01"),
                     equity=D("10000"), account_currency="USD", source="TEST",
                     approved_at=T0)
    with pytest.raises(MissingApprovalOrigin):
        RiskApproval(signal_id="sig1", decision=decision(), volume=D("0.01"),
                     equity=D("10000"), account_currency="USD", source="TEST",
                     approved_at=T0, origin=None)
    with pytest.raises(ValueError):
        RiskApproval(signal_id="sig1", decision=decision(), volume=D("0.01"),
                     equity=D("10000"), account_currency="USD", source="TEST",
                     approved_at=T0, origin="")
    with pytest.raises(ValueError):
        RiskApproval(signal_id="sig1", decision=decision(), volume=D("0.01"),
                     equity=D("10000"), account_currency="USD", source="TEST",
                     approved_at=T0, origin="OPERATIONAL_FOUNDATION")
    with pytest.raises(ValueError):
        RiskApproval(signal_id="sig1", decision=decision(), volume=D("0.01"),
                     equity=D("10000"), account_currency="USD", source="TEST",
                     approved_at=T0, origin=object())


def test_sim07_wrapper_requires_an_explicit_origin_and_never_defaults_operational():
    signal = _long_signal()
    with pytest.raises(TypeError):
        approval_from_decision(
            signal, decision(intent_id=signal.signal_id), volume=D("0.01"),
            equity=D("10000"), account_currency="USD", source="TEST",
            approved_at=signal.evaluation_time)
    with pytest.raises(MissingApprovalOrigin):
        approval_from_decision(
            signal, decision(intent_id=signal.signal_id), volume=D("0.01"),
            equity=D("10000"), account_currency="USD", source="TEST",
            approved_at=signal.evaluation_time, origin=None)


def test_sim07_forged_origin_is_rejected_by_the_engine():
    signal = _long_signal()
    for forged in (None, "", "OPERATIONAL_FOUNDATION", object()):
        forged_approval = approval(signal)
        object.__setattr__(forged_approval, "origin", forged)
        result = _run([signal], _gap_feed(),
                      approvals={signal.signal_id: forged_approval})
        assert result.trades == ()
        assert result.rejections[0].reason is RejectionCode.RISK_APPROVAL_MISMATCH
        assert "origin" in result.rejections[0].detail


def test_sim07_both_valid_origins_are_preserved_through_the_lifecycle():
    signal = _long_signal()
    for origin in (ApprovalOrigin.OPERATIONAL_FOUNDATION,
                   ApprovalOrigin.RESEARCH_SYNTHETIC):
        result = _run([signal], _gap_feed(),
                      approvals={signal.signal_id: approval(signal, origin=origin)})
        trade = result.trades[0]
        assert trade.approval_origin == origin.value
        data = summarize(result)
        assert data["trades"][0]["approval_origin"] == origin.value
        assert data["approval_origins"] == {origin.value: 1}


def test_sim07_serialization_round_trip_preserves_origin_and_rejects_bad_payloads():
    signal = _long_signal()
    original = approval(signal, origin=ApprovalOrigin.RESEARCH_SYNTHETIC)
    payload = original.to_dict()
    restored = RiskApproval.from_dict(payload)
    assert restored == original
    assert restored.origin is ApprovalOrigin.RESEARCH_SYNTHETIC
    assert restored.to_dict() == payload

    for bad in (None, ""):
        broken = dict(payload)
        broken["origin"] = bad
        with pytest.raises((MissingApprovalOrigin, ValueError)):
            RiskApproval.from_dict(broken)
    broken = dict(payload)
    broken["origin"] = "INVALID"
    with pytest.raises(ValueError):
        RiskApproval.from_dict(broken)
    broken = dict(payload)
    del broken["origin"]
    with pytest.raises(MissingApprovalOrigin):
        RiskApproval.from_dict(broken)


# ─────────────────────────────────────────────────────────────────────────────
# Determinism, replay and report stability
# ─────────────────────────────────────────────────────────────────────────────

def test_sim06_report_serialization_and_digest_are_deterministic(tmp_path):
    signal = _long_signal()
    first = _run([signal], _gap_feed())
    second = _run([signal], _gap_feed())
    assert first.digest() == second.digest()
    assert summarize(first) == summarize(second)
    assert json.dumps(summarize(first), sort_keys=True) == json.dumps(
        summarize(second), sort_keys=True)
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    write_json(first, a)
    write_json(second, b)
    assert a.read_bytes() == b.read_bytes()
    payload = json.loads(a.read_text())
    assert payload["unresolved_trades"][0]["classification"] == "INTERNAL_DATA_GAP"


def test_sim06_replay_produces_the_same_trades_events_and_gap_evidence():
    signal = _long_signal()
    first = _run([signal], _gap_feed())
    second = _run([signal], _gap_feed())
    assert first.trades == second.trades
    assert first.events == second.events
    assert first.rejections == second.rejections
    assert first.final_equity == second.final_equity
    assert first.trades[0].gap.to_dict() == second.trades[0].gap.to_dict()


# ─────────────────────────────────────────────────────────────────────────────
# Additional audit findings and invariant checks
# ─────────────────────────────────────────────────────────────────────────────

def test_sim04_observed_exit_spread_is_not_replaced_by_the_entry_spread():
    from app.simulation.models import Ohlc
    from tests.simulation.support import bidask_bar

    def quote(minute, mid_open, mid_high, mid_low, mid_close, spread):
        half = D(str(spread)) / D("2")
        return bidask_bar(
            "XAUUSD", T0 + timedelta(minutes=minute),
            Ohlc(D(str(mid_open)) - half, D(str(mid_high)) - half,
                 D(str(mid_low)) - half, D(str(mid_close)) - half),
            Ohlc(D(str(mid_open)) + half, D(str(mid_high)) + half,
                 D(str(mid_low)) + half, D(str(mid_close)) + half),
        )

    signal = make_signal(evaluation=T0, entry=D("2000"), stop=D("1940"),
                         target=D("2140"))
    bars = (quote(0, 2000, 2000, 2000, 2000, 10),
            quote(1, 2130, 2145, 2129, 2140, 2))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, volume=D("0.01"),
                                    equity=D("20000"))}, D("20000"),
        CostSchedule(), market_calendar=None)
    trade = result.trades[0]
    assert trade.result is TradeResult.TARGET
    assert trade.entry_spread == D("10")
    assert trade.exit_spread == D("2")
    assert trade.spread_cost == D("6")
    assert trade.spread_adjusted_pnl == D("135")


def test_sim01_replayed_signal_cannot_create_a_second_trade():
    signal = _long_signal()
    result = _run([signal, signal], _gap_feed())
    assert len(result.trades) == 1
    assert [item.reason for item in result.rejections] == [
        RejectionCode.DUPLICATE_SIGNAL]


def test_sim05_stale_approval_equity_is_rejected_after_a_resolved_trade():
    first = _long_signal(T0, signal_id="SIG_WIN")
    second = make_signal(evaluation=T0 + timedelta(minutes=5), entry=D("2000"),
                         stop=D("1990"), target=D("2020"),
                         signal_id="SIG_STALE")
    bars = [
        _bar(0, "2000", "2001", "1999", "2000"),
        _bar(1, "2000", "2021", "1999", "2020"),
        _bar(5, "2000", "2001", "1999", "2000"),
        _bar(7, "2000", "2001", "1999", "2000"),
    ]
    approvals = {
        first.signal_id: approval(first, equity=D("10000")),
        second.signal_id: approval(second, equity=D("10000"),
                                   approved_at=T0 + timedelta(minutes=5)),
    }
    result = _run([first, second], bars, approvals=approvals)
    assert [item.signal_id for item in result.trades] == [first.signal_id]
    assert result.rejections[0].reason is RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH


def test_data_gap_rejects_naive_detection_time():
    bar = _bar(0, "2000", "2001", "1999", "2000")
    post = _bar(2, "2000", "2001", "1999", "2000")
    with pytest.raises(ValueError):
        DataGap(
            classification=GapClassification.INTERNAL_DATA_GAP,
            detected_at=datetime(2026, 1, 6, 12, 0),
            reason="naive",
            last_valid_bar=bar,
            first_post_gap_bar=post,
            expected_next_timestamp=bar.end_time,
            missing_interval_start=bar.end_time,
            missing_interval_end=post.start_time,
            missing_candle_count=1,
            gap_duration=timedelta(minutes=1),
        )
