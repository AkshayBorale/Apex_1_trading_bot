"""TVH-124: account, positions, deals, each market symbol and FX expire independently."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import pytest
from harness import synthetic_factory as f
from harness.costs import FxConversion, validate_costs
from harness.freshness import validate_market_data_by_symbol
from harness.integrity import digest
from harness.models import DailyRiskState, FreshnessPolicy, Outcome, PnlComponent
from harness.pnl import validate_drawdown

A="SYNTH_ACCOUNT_001"; S="SYNTH_SERVER_001"
def state_for(snap): return DailyRiskState(A,S,snap.broker_date,D("10000"),D("10000"),False,0,0,None)
def with_positions(items,*,captured_at=None):
    cap=f.position_capture(items); cap=replace(cap,captured_at=captured_at or f.NOW,payload_hash=""); return replace(cap,payload_hash=digest(cap))
def with_deals(items,*,captured_at=None):
    cap=f.deal_capture(items); cap=replace(cap,captured_at=captured_at or f.NOW,payload_hash=""); return replace(cap,payload_hash=digest(cap))
def run(snap=None,positions=None,deals=None,**kwargs):
    snap=snap or f.account(); positions=positions or with_positions(()); deals=deals or with_deals(())
    return validate_drawdown(snap,state_for(snap),deals,positions,f.NOW,**kwargs)[0]

def test_D01_fresh_account_positions_and_deals_accept():
    decision=run()
    assert decision.accepted and decision.outcome.value=="ACCEPT_FOR_SYNTHETIC_TEST"

def test_D02_fresh_account_with_stale_positions_rejected():
    pos=replace(f.position(),timestamp=f.NOW-timedelta(minutes=5),payload_hash=""); pos=replace(pos,payload_hash=digest(pos)); d=run(positions=with_positions((pos,)))
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D03_fresh_account_positions_with_stale_deals_rejected():
    deal=f.deal(timestamp=f.NOW-timedelta(minutes=5)); d=run(deals=with_deals((deal,)))
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D04_stale_account_rejected():
    snap=f.account(timestamp=f.NOW-timedelta(minutes=5)); d=run(snap=snap)
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D05_future_position_timestamp_rejected():
    pos=replace(f.position(),timestamp=f.NOW+timedelta(seconds=1),payload_hash=""); pos=replace(pos,payload_hash=digest(pos)); d=run(positions=with_positions((pos,)))
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D06_future_deal_timestamp_rejected():
    deal=f.deal(timestamp=f.NOW+timedelta(seconds=1)); d=run(deals=with_deals((deal,)))
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D07_stale_btc_fresh_eth_rejects_btc_independently():
    data=(f.market_data("BTCUSD",timestamp=f.NOW-timedelta(minutes=2)),f.market_data("ETHUSD"))
    d=validate_market_data_by_symbol(data,f.NOW,expected_account=A,expected_server=S,max_age_by_symbol={"BTCUSD":30,"ETHUSD":30})
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D08_fresh_btc_stale_eth_rejects_eth_independently():
    data=(f.market_data("BTCUSD"),f.market_data("ETHUSD",timestamp=f.NOW-timedelta(minutes=2)))
    d=validate_market_data_by_symbol(data,f.NOW,expected_account=A,expected_server=S,max_age_by_symbol={"BTCUSD":30,"ETHUSD":30})
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D09_stale_xauusd_rejected():
    data=(f.market_data("XAUUSD",timestamp=f.NOW-timedelta(minutes=1)),)
    d=validate_market_data_by_symbol(data,f.NOW,expected_account=A,expected_server=S,max_age_by_symbol={"XAUUSD":5})
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D10_missing_position_timestamp_rejected():
    pos=replace(f.position(),timestamp=None); d=run(positions=with_positions((pos,)))
    assert d.outcome is Outcome.REJECT_INVALID_TIMESTAMP and not d.accepted

def test_D11_missing_deal_timestamp_rejected():
    deal=replace(f.deal(),timestamp=None); d=run(deals=with_deals((deal,)))
    assert d.outcome is Outcome.REJECT_INVALID_TIMESTAMP and not d.accepted

def test_D12_inconsistent_snapshot_window_rejected_without_fallback():
    snap=f.account(timestamp=f.NOW-timedelta(seconds=20))
    d=run(snap=snap,max_snapshot_span_seconds=10,freshness_policy=FreshnessPolicy(60,60,60))
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted

def test_D13_missing_position_capture_time_has_no_account_timestamp_fallback():
    cap=with_positions(()); cap=replace(cap,captured_at=None,payload_hash=""); cap=replace(cap,payload_hash=digest(cap))
    d=run(positions=cap)
    assert d.outcome is Outcome.REJECT_INVALID_TIMESTAMP and not d.accepted

@pytest.mark.parametrize("surface",["account","positions","deals"],ids=["D14_account","D14_positions","D14_deals"])
def test_D14_any_required_stale_surface_rejects(surface):
    snap=f.account(); positions=with_positions(()); deals=with_deals(())
    if surface=="account": snap=f.account(timestamp=f.NOW-timedelta(minutes=5))
    elif surface=="positions": positions=with_positions((),captured_at=f.NOW-timedelta(minutes=5))
    else: deals=with_deals((),captured_at=f.NOW-timedelta(minutes=5))
    decision=run(snap,positions,deals)
    assert decision.outcome is Outcome.REJECT_STALE and not decision.accepted

def test_D15_stale_fx_conversion_rejected():
    component=PnlComponent("SYNTH_FX_COST","commission",D("1"),"EUR","SYNTH_FX_1","SYNTH_DEAL_1")
    fx=FxConversion("EUR","USD",D("1.1"),f.NOW-timedelta(minutes=5),"SYNTH_FX_1")
    decision,_=validate_costs((component,),"USD",f.NOW,(fx,),max_fx_age_seconds=60)
    assert decision.outcome is Outcome.REJECT_STALE and not decision.accepted
